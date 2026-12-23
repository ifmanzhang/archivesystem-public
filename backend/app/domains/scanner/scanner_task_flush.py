from __future__ import annotations

from pathlib import Path
from typing import Callable

from backend.app.domains.scanner.scanner_models import EmbeddingTask, ScanStats, ThumbnailTask


def flush_embedding_tasks(
    conn,
    tasks: list[EmbeddingTask],
    *,
    vector_store,
    embedder,
    qdrant_collection: str,
    sidecar_path: Path,
    stats: ScanStats,
    write_embedding_batch: Callable[..., None],
    mark_asset_failed: Callable[[object, str, str], None],
) -> set[str]:
    try:
        write_embedding_batch(
            conn,
            tasks,
            vector_store=vector_store,
            embedder=embedder,
            qdrant_collection=qdrant_collection,
            sidecar_path=sidecar_path,
        )
        return set()
    except Exception:
        failed_asset_ids: set[str] = set()
        for task in tasks:
            try:
                write_embedding_batch(
                    conn,
                    [task],
                    vector_store=vector_store,
                    embedder=embedder,
                    qdrant_collection=qdrant_collection,
                    sidecar_path=sidecar_path,
                )
            except Exception as exc:
                failed_asset_ids.add(task.asset_id)
                stats.failed_files += 1
                mark_asset_failed(conn, task.asset_id, f"Embedding failed: {exc}")
        return failed_asset_ids


def flush_thumbnail_tasks(
    conn,
    tasks: list[ThumbnailTask],
    *,
    sidecar_path: Path,
    stats: ScanStats,
    workers: int,
    raw_full_decode_fallback: bool,
    build_thumbnail_results: Callable[..., object],
    write_thumbnail_artifact: Callable[..., str],
    mark_asset_thumbnail_failed: Callable[..., None],
) -> None:
    for result in build_thumbnail_results(
        tasks,
        workers=workers,
        raw_full_decode_fallback=raw_full_decode_fallback,
    ):
        if result.thumbnail is not None:
            try:
                write_thumbnail_artifact(
                    conn,
                    result.task.asset_id,
                    result.thumbnail,
                    sidecar_path,
                    commit=False,
                    generation_method=result.generation_method,
                )
            except Exception as exc:
                stats.failed_files += 1
                mark_asset_thumbnail_failed(conn, result.task.asset_id, f"Thumbnail write failed: {exc}", commit=False)
        else:
            stats.failed_files += 1
            mark_asset_thumbnail_failed(
                conn,
                result.task.asset_id,
                result.error or "Cannot build thumbnail from this file",
                commit=False,
            )
    conn.commit()
