from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.app.domains.thumbnails.derivatives import is_valid_jpeg_bytes, thumbnail_bytes_with_method as default_thumbnail_bytes_with_method
from backend.app.domains.jobs.job_manager import JobManager
from backend.app.domains.scanner.scanner_db import mark_asset_failed, mark_asset_thumbnail_failed
from backend.app.domains.scanner.scanner_embeddings import (
    ensure_primary_image_embedding_task,
    image_embedding_targets,
    write_embedding_batch,
)
from backend.app.domains.scanner.scanner_jobs import (
    WorkerJobCancelledBeforeStart,
    finish_job,
    job_run_result,
    mark_job_failed,
    start_or_resume_job,
)
from backend.app.domains.scanner.scanner_models import EmbeddingTask, ScanStats, ThumbnailTask
from backend.app.domains.scanner.scanner_progress import embedder_batch_size, job_lifecycle_decision, prioritize_rows, update_job
from backend.app.domains.scanner.scanner_queries import missing_embedding_rows
from backend.app.domains.scanner.scanner_task_flush import flush_embedding_tasks, flush_thumbnail_tasks
from backend.app.domains.scanner.scanner_thumbnail_pipeline import build_thumbnail_results
from backend.app.domains.scanner.scanner_thumbnails import thumbnail_missing, write_thumbnail_artifact
from backend.app.infrastructure.vector_store import InMemoryVectorStore, QdrantVectorStore

_OPENCLIP_CACHE_HINT = (
    "OpenCLIP model weights are unavailable and automatic download failed. "
    "Check network access, then retry vector generation or run "
    "scripts\\windows\\download-openclip.ps1."
)


def backfill_missing_embeddings(
    conn,
    *,
    root_id: str,
    root_path: Path,
    sidecar_path: Path,
    vector_store: InMemoryVectorStore | QdrantVectorStore,
    embedder,
    qdrant_collection: str,
    vector_dim: int,
    embedding_batch_size: int | None = None,
    thumbnail_workers: int = 4,
    raw_full_decode_fallback: bool = True,
    limit: int | None = None,
    folder_path: str | None = None,
    priority_asset_ids: list[str] | None = None,
    allowed_asset_ids: list[str] | set[str] | None = None,
    job_id: str | None = None,
    thumbnail_bytes_with_method=default_thumbnail_bytes_with_method,
) -> dict[str, Any]:
    try:
        job_id = start_or_resume_job(conn, job_id=job_id, root_id=root_id, job_type="embedding", phase="planning")
    except WorkerJobCancelledBeforeStart as cancelled:
        return job_run_result(conn, cancelled.job_id)
    stats = ScanStats()
    flush_size = max(1, embedding_batch_size or embedder_batch_size(embedder))
    update_job(conn, job_id, stats, phase="embedding_loading", force=True)
    targets = image_embedding_targets(embedder, qdrant_collection=qdrant_collection, vector_dim=vector_dim)
    for target in targets:
        vector_store.ensure_collection(target.qdrant_collection, target.vector_dim)

    rows = []
    remaining = max(1, int(limit)) if limit is not None else None
    for target in targets:
        target_limit = remaining if remaining is not None else None
        target_rows = missing_embedding_rows(
            conn,
            root_id=root_id,
            model_id=target.model_id,
            qdrant_collection=target.qdrant_collection,
            folder_path=folder_path,
            asset_ids=allowed_asset_ids,
            limit=target_limit,
        )
        for row in target_rows:
            rows.append({**dict(row), "_embedding_target": target})
        if remaining is not None:
            remaining = max(0, remaining - len(target_rows))
            if remaining <= 0:
                break
    rows = prioritize_rows(rows, priority_asset_ids, key="asset_id")
    JobManager(conn).insert_items(
        job_id,
        "embedding",
        [{"asset_id": row["asset_id"], "relative_path": row["relative_path"]} for row in rows],
    )
    stats.total_files = len(rows)
    update_job(conn, job_id, stats, phase="embedding_preprocessing", force=True)

    embedding_tasks: list[EmbeddingTask] = []
    thumbnail_tasks: list[ThumbnailTask] = []
    try:
        if rows and not preload_embedding_model(conn, job_id, rows=rows, stats=stats, embedder=embedder):
            return job_run_result(conn, job_id)
        for row in rows:
            if job_lifecycle_decision(conn, job_id, phase="embedding_preprocessing", safe_boundary="embedding:queue")["should_stop"]:
                break
            file_path = root_path / row["relative_path"]
            try:
                JobManager(conn).update_item(job_id=job_id, stage="embedding", asset_id=row["asset_id"], status="running")
                if not file_path.exists() or not file_path.is_file():
                    raise FileNotFoundError("Source file is missing")
                target = row["_embedding_target"]
                task = ensure_primary_image_embedding_task(
                    conn,
                    asset_id=row["asset_id"],
                    file_path=file_path,
                    content_signature=row["content_signature"],
                    vector_store=vector_store,
                    embedder=target.embedder,
                    qdrant_collection=target.qdrant_collection,
                    vector_dim=target.vector_dim,
                )
                if task is not None:
                    embedding_tasks.append(task)
                    if thumbnail_missing(conn, row["asset_id"]):
                        thumbnail_tasks.append(ThumbnailTask(asset_id=row["asset_id"], file_path=file_path))
                else:
                    stats.processed_files += 1
                    stats.skipped_files += 1
                    JobManager(conn).update_item(job_id=job_id, stage="embedding", asset_id=row["asset_id"], status="skipped")
            except Exception as exc:
                stats.processed_files += 1
                stats.failed_files += 1
                mark_asset_failed(conn, row["asset_id"], f"Embedding queue failed: {exc}")
                JobManager(conn).update_item(
                    job_id=job_id,
                    stage="embedding",
                    asset_id=row["asset_id"],
                    status="failed",
                    error_message=str(exc),
                )

            if len(embedding_tasks) >= flush_size:
                flush_ready_embedding_tasks(
                    conn,
                    embedding_tasks,
                    thumbnail_tasks=thumbnail_tasks,
                    sidecar_path=sidecar_path,
                    stats=stats,
                    workers=thumbnail_workers,
                    raw_full_decode_fallback=raw_full_decode_fallback,
                    vector_store=vector_store,
                    embedder=embedder,
                    qdrant_collection=qdrant_collection,
                    job_id=job_id,
                    thumbnail_bytes_with_method=thumbnail_bytes_with_method,
                )
            update_job(conn, job_id, stats, phase="embedding_preprocessing")

        cancelled = bool(job_lifecycle_decision(conn, job_id, phase="embedding_preprocessing", safe_boundary="embedding:post_queue")["should_stop"])
        if not cancelled and thumbnail_tasks:
            update_job(conn, job_id, stats, phase="thumbnailing", force=True)
            flush_embedding_thumbnails(
                conn,
                thumbnail_tasks,
                sidecar_path=sidecar_path,
                stats=stats,
                workers=thumbnail_workers,
                raw_full_decode_fallback=raw_full_decode_fallback,
                thumbnail_bytes_with_method=thumbnail_bytes_with_method,
            )
            thumbnail_tasks.clear()
        if not cancelled and embedding_tasks:
            update_job(conn, job_id, stats, phase="embedding_inference", force=True)
            mark_flushed_embedding_items(
                conn,
                embedding_tasks,
                failed_asset_ids=flush_embedding_tasks(
                    conn,
                    embedding_tasks,
                    vector_store=vector_store,
                    embedder=embedder,
                    qdrant_collection=qdrant_collection,
                    sidecar_path=sidecar_path,
                    stats=stats,
                    write_embedding_batch=write_embedding_batch,
                    mark_asset_failed=mark_asset_failed,
                ),
                stats=stats,
                job_id=job_id,
            )
            embedding_tasks.clear()
            update_job(conn, job_id, stats, phase="qdrant_upsert", force=True)

        cancelled = bool(job_lifecycle_decision(conn, job_id, phase="qdrant_upsert", safe_boundary="embedding:final")["should_stop"])
        final_status = embedding_final_status(stats, cancelled=cancelled)
        final_phase = "cancelled" if cancelled else "failed" if final_status == "failed" else "completed"
        finish_job(
            conn,
            job_id,
            stats,
            status=final_status,
            phase=final_phase,
            error_message=(
                "All embedding items failed; check OpenCLIP model cache, Qdrant, or source file access."
                if final_status == "failed"
                else None
            ),
        )
    except Exception as exc:
        mark_job_failed(conn, job_id, exc)
        raise

    return job_run_result(conn, job_id)


def preload_embedding_model(conn, job_id: str, *, rows, stats: ScanStats, embedder) -> bool:
    preload = getattr(embedder, "preload", None)
    if not callable(preload):
        return True
    try:
        update_job(conn, job_id, stats, phase="embedding_loading", force=True)
        preload()
        return True
    except Exception as exc:
        message = embedding_model_error_message(exc)
        stats.processed_files = stats.total_files
        stats.failed_files = stats.total_files
        manager = JobManager(conn)
        for row in rows:
            manager.update_item(
                job_id=job_id,
                stage="embedding",
                asset_id=row["asset_id"],
                status="failed",
                error_message=message,
            )
        update_job(conn, job_id, stats, phase="failed", force=True)
        mark_job_failed(conn, job_id, message)
        return False


def embedding_model_error_message(error: Exception) -> str:
    raw = str(error)
    lowered = raw.lower()
    if "openclip" in lowered and ("weight" in lowered or "cache" in lowered or "缓存" in raw or "权重" in raw):
        return _OPENCLIP_CACHE_HINT
    return f"Embedding model failed to load: {raw}"


def embedding_final_status(stats: ScanStats, *, cancelled: bool) -> str:
    if cancelled:
        return "cancelled"
    if (
        stats.total_files > 0
        and stats.processed_files >= stats.total_files
        and stats.failed_files >= stats.total_files
        and stats.updated_assets == 0
        and stats.skipped_files == 0
    ):
        return "failed"
    if stats.failed_files:
        return "completed_with_errors"
    return "completed"


def flush_ready_embedding_tasks(
    conn,
    embedding_tasks: list[EmbeddingTask],
    *,
    thumbnail_tasks: list[ThumbnailTask],
    sidecar_path: Path,
    stats: ScanStats,
    workers: int,
    raw_full_decode_fallback: bool,
    vector_store: InMemoryVectorStore | QdrantVectorStore,
    embedder,
    qdrant_collection: str,
    job_id: str,
    thumbnail_bytes_with_method=default_thumbnail_bytes_with_method,
) -> None:
    if thumbnail_tasks:
        update_job(conn, job_id, stats, phase="thumbnailing", force=True)
        flush_embedding_thumbnails(
            conn,
            thumbnail_tasks,
            sidecar_path=sidecar_path,
            stats=stats,
            workers=workers,
            raw_full_decode_fallback=raw_full_decode_fallback,
            thumbnail_bytes_with_method=thumbnail_bytes_with_method,
        )
        thumbnail_tasks.clear()
    update_job(conn, job_id, stats, phase="embedding_inference", force=True)
    failed_asset_ids = flush_embedding_tasks(
        conn,
        embedding_tasks,
        vector_store=vector_store,
        embedder=embedder,
        qdrant_collection=qdrant_collection,
        sidecar_path=sidecar_path,
        stats=stats,
        write_embedding_batch=write_embedding_batch,
        mark_asset_failed=mark_asset_failed,
    )
    mark_flushed_embedding_items(conn, embedding_tasks, failed_asset_ids=failed_asset_ids, stats=stats, job_id=job_id)
    embedding_tasks.clear()


def flush_embedding_thumbnails(
    conn,
    thumbnail_tasks: list[ThumbnailTask],
    *,
    sidecar_path: Path,
    stats: ScanStats,
    workers: int,
    raw_full_decode_fallback: bool,
    thumbnail_bytes_with_method=default_thumbnail_bytes_with_method,
) -> None:
    flush_thumbnail_tasks(
        conn,
        thumbnail_tasks,
        sidecar_path=sidecar_path,
        stats=stats,
        workers=workers,
        raw_full_decode_fallback=raw_full_decode_fallback,
        build_thumbnail_results=lambda tasks, workers, raw_full_decode_fallback: build_embedding_thumbnail_results(
            tasks,
            workers=workers,
            raw_full_decode_fallback=raw_full_decode_fallback,
            thumbnail_bytes_with_method=thumbnail_bytes_with_method,
        ),
        write_thumbnail_artifact=write_embedding_thumbnail_artifact,
        mark_asset_thumbnail_failed=mark_asset_thumbnail_failed,
    )


def build_embedding_thumbnail_results(
    tasks: list[ThumbnailTask],
    *,
    workers: int,
    raw_full_decode_fallback: bool,
    thumbnail_bytes_with_method=default_thumbnail_bytes_with_method,
):
    return build_thumbnail_results(
        tasks,
        workers=workers,
        raw_full_decode_fallback=raw_full_decode_fallback,
        thumbnail_bytes_with_method=thumbnail_bytes_with_method,
    )


def write_embedding_thumbnail_artifact(
    conn,
    asset_id: str,
    thumbnail: bytes,
    sidecar_path: Path,
    *,
    commit: bool = True,
    generation_method: str | None = None,
) -> str:
    return write_thumbnail_artifact(
        conn,
        asset_id,
        thumbnail,
        sidecar_path,
        is_valid_jpeg=is_valid_jpeg_bytes,
        commit=commit,
        generation_method=generation_method,
    )


def mark_flushed_embedding_items(
    conn,
    tasks: list[EmbeddingTask],
    *,
    failed_asset_ids: set[str],
    stats: ScanStats,
    job_id: str,
) -> None:
    stats.processed_files += len(tasks)
    stats.updated_assets += max(0, len(tasks) - len(failed_asset_ids))
    for task in tasks:
        JobManager(conn).update_item(
            job_id=job_id,
            stage="embedding",
            asset_id=task.asset_id,
            status="failed" if task.asset_id in failed_asset_ids else "done",
        )
