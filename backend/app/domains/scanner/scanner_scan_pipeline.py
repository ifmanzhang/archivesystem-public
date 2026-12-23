from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable

from backend.app.domains.jobs.job_manager import JobManager
from backend.app.media_types import (
    JPEG_EXTENSIONS,
    is_ignored_filesystem_entry,
    media_type_for,
)
from backend.app.domains.scanner.scanner_db import record_failed_file
from backend.app.domains.scanner.scanner_jobs import (
    WorkerJobCancelledBeforeStart,
    finish_job,
    job_run_result,
    mark_job_failed,
    start_or_resume_job,
)
from backend.app.domains.scanner.scanner_embeddings import image_embedding_targets
from backend.app.domains.scanner.scanner_models import EmbeddingTask, ScanStats, ThumbnailTask
from backend.app.domains.scanner.scanner_progress import embedder_batch_size, job_lifecycle_decision, update_job
from backend.app.core.security import SIDECAR_DIRNAME, is_sidecar_path, relative_to_root


def scan_root(
    conn,
    *,
    root_id: str,
    root_path: Path,
    sidecar_path: Path,
    vector_store,
    embedder,
    qdrant_collection: str,
    vector_dim: int,
    exiftool_path: Path | None = None,
    embedding_batch_size: int | None = None,
    thumbnail_workers: int = 4,
    raw_full_decode_fallback: bool = True,
    generate_thumbnails: bool = True,
    generate_embeddings: bool = True,
    job_id: str | None = None,
    extract_file_metadata: bool = True,
    include_jpegs: bool = True,
    allowed_relative_paths: set[str] | list[str] | None = None,
    index_file_func: Callable[..., Any],
    flush_thumbnail_tasks: Callable[..., None],
    flush_embedding_tasks: Callable[..., None],
) -> dict[str, Any]:
    allowed_set = {str(item).replace("\\", "/").strip("/") for item in allowed_relative_paths or []}
    try:
        job_id = start_or_resume_job(
            conn,
            job_id=job_id,
            root_id=root_id,
            job_type="scan",
            phase="discovering",
        )
    except WorkerJobCancelledBeforeStart as cancelled:
        return job_run_result(conn, cancelled.job_id)

    stats = ScanStats()
    embedding_tasks: list[EmbeddingTask] = []
    thumbnail_tasks: list[ThumbnailTask] = []
    scan_item_buffer: list[dict[str, Any]] = []
    flush_size = max(1, embedding_batch_size or embedder_batch_size(embedder)) if generate_embeddings else 1
    thumbnail_flush_size = max(flush_size, max(1, thumbnail_workers))

    def flush_scan_items() -> None:
        if not scan_item_buffer:
            return
        JobManager(conn).insert_items(job_id, "scan", scan_item_buffer)
        scan_item_buffer.clear()

    try:
        if generate_embeddings:
            for target in image_embedding_targets(embedder, qdrant_collection=qdrant_collection, vector_dim=vector_dim):
                vector_store.ensure_collection(target.qdrant_collection, target.vector_dim)
        cancelled = False
        for current_dir, dirnames, filenames in os.walk(root_path):
            if job_lifecycle_decision(
                conn,
                job_id,
                phase="discovering",
                safe_boundary="scan:directory",
                before_cancel=flush_scan_items,
            )["should_stop"]:
                cancelled = True
                break
            if SIDECAR_DIRNAME in dirnames:
                dirnames.remove(SIDECAR_DIRNAME)
            dirnames[:] = [dirname for dirname in dirnames if not is_ignored_filesystem_entry(Path(dirname))]
            for filename in filenames:
                if job_lifecycle_decision(
                    conn,
                    job_id,
                    phase="discovering",
                    safe_boundary="scan:file",
                    before_cancel=flush_scan_items,
                )["should_stop"]:
                    cancelled = True
                    break
                if is_ignored_filesystem_entry(Path(filename)):
                    continue
                file_path = Path(current_dir) / filename
                if is_sidecar_path(root_path, file_path):
                    continue
                relative_path = relative_to_root(root_path, file_path)
                if allowed_relative_paths is not None and relative_path not in allowed_set:
                    continue
                stats.total_files += 1
                media_type = media_type_for(file_path)
                if media_type is None:
                    stats.processed_files += 1
                    stats.skipped_files += 1
                    scan_item_buffer.append(
                        {
                            "relative_path": relative_path,
                            "status": "skipped",
                            "error_message": "Unsupported media type",
                        }
                    )
                    if len(scan_item_buffer) >= 256:
                        flush_scan_items()
                    update_job(conn, job_id, stats, phase="discovering")
                    continue
                if not include_jpegs and media_type == "image" and file_path.suffix.lower() in JPEG_EXTENSIONS:
                    stats.processed_files += 1
                    stats.skipped_files += 1
                    scan_item_buffer.append(
                        {
                            "relative_path": relative_path,
                            "status": "skipped",
                            "error_message": "JPEG import disabled for this scan",
                        }
                    )
                    if len(scan_item_buffer) >= 256:
                        flush_scan_items()
                    update_job(conn, job_id, stats, phase="discovering")
                    continue
                stats.processed_files += 1
                try:
                    result = index_file_func(
                        conn,
                        root_id=root_id,
                        root_path=root_path,
                        sidecar_path=sidecar_path,
                        file_path=file_path,
                        media_type=media_type,
                        vector_store=vector_store,
                        embedder=embedder,
                        qdrant_collection=qdrant_collection,
                        vector_dim=vector_dim,
                        exiftool_path=exiftool_path,
                        generate_thumbnails=generate_thumbnails,
                        generate_embeddings=generate_embeddings,
                        extract_file_metadata=extract_file_metadata,
                    )
                    if result.status == "created":
                        stats.created_assets += 1
                    elif result.status == "updated":
                        stats.updated_assets += 1
                    result_embedding_tasks = list(result.embedding_tasks or [])
                    if not result_embedding_tasks and result.embedding_task is not None:
                        result_embedding_tasks = [result.embedding_task]
                    embedding_tasks.extend(result_embedding_tasks)
                    if result.thumbnail_task is not None:
                        thumbnail_tasks.append(result.thumbnail_task)
                    scan_item_buffer.append({"relative_path": relative_path, "status": "done"})
                except Exception as exc:
                    stats.failed_files += 1
                    record_failed_file(conn, root_id, root_path, file_path, media_type, str(exc))
                    scan_item_buffer.append(
                        {
                            "relative_path": relative_path,
                            "status": "failed",
                            "diagnostic": {"error": str(exc)},
                            "error_message": str(exc),
                        }
                    )
                if len(scan_item_buffer) >= 256:
                    flush_scan_items()
                if len(thumbnail_tasks) >= thumbnail_flush_size:
                    flush_thumbnail_tasks(
                        conn,
                        thumbnail_tasks,
                        sidecar_path=sidecar_path,
                        stats=stats,
                        workers=thumbnail_workers,
                        raw_full_decode_fallback=raw_full_decode_fallback,
                    )
                    thumbnail_tasks.clear()
                if len(embedding_tasks) >= flush_size:
                    if thumbnail_tasks:
                        flush_thumbnail_tasks(
                            conn,
                            thumbnail_tasks,
                            sidecar_path=sidecar_path,
                            stats=stats,
                            workers=thumbnail_workers,
                            raw_full_decode_fallback=raw_full_decode_fallback,
                        )
                        thumbnail_tasks.clear()
                    flush_embedding_tasks(
                        conn,
                        embedding_tasks,
                        vector_store=vector_store,
                        embedder=embedder,
                        qdrant_collection=qdrant_collection,
                        sidecar_path=sidecar_path,
                        stats=stats,
                    )
                    embedding_tasks.clear()
                update_job(conn, job_id, stats, phase="discovering")
            flush_scan_items()
            if cancelled:
                break

        if not cancelled and thumbnail_tasks:
            flush_thumbnail_tasks(
                conn,
                thumbnail_tasks,
                sidecar_path=sidecar_path,
                stats=stats,
                workers=thumbnail_workers,
                raw_full_decode_fallback=raw_full_decode_fallback,
            )
            thumbnail_tasks.clear()
            update_job(conn, job_id, stats, phase="thumbnailing")

        if not cancelled and embedding_tasks:
            flush_embedding_tasks(
                conn,
                embedding_tasks,
                vector_store=vector_store,
                embedder=embedder,
                qdrant_collection=qdrant_collection,
                sidecar_path=sidecar_path,
                stats=stats,
            )
            embedding_tasks.clear()
            update_job(conn, job_id, stats, phase="embedding_inference")

        final_status = "cancelled" if cancelled else "completed_with_errors" if stats.failed_files else "completed"
        finish_job(conn, job_id, stats, status=final_status, phase="cancelled" if cancelled else "completed")
    except Exception as exc:
        mark_job_failed(conn, job_id, exc)
        raise

    return job_run_result(conn, job_id)
