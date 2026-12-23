from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Iterator

from backend.app.infrastructure.exiftool.metadata import extract_metadata
from backend.app.domains.scanner.scanner_db import mark_asset_failed, mark_asset_thumbnail_failed
from backend.app.domains.scanner.scanner_embedding_pipeline import backfill_missing_embeddings as _backfill_missing_embeddings_impl
from backend.app.domains.scanner.scanner_embeddings import write_embedding_batch as _write_embedding_batch
from backend.app.domains.scanner.scanner_file_index import index_file as _index_file_impl
from backend.app.domains.scanner.scanner_metadata_pipeline import backfill_metadata as _backfill_metadata_impl
from backend.app.domains.scanner.scanner_models import EmbeddingTask, FileIndexResult, ScanStats, ThumbnailResult, ThumbnailTask
from backend.app.domains.scanner.scanner_scan_pipeline import scan_root as _scan_root_impl
from backend.app.domains.scanner.scanner_task_flush import flush_embedding_tasks as _flush_embedding_tasks_impl
from backend.app.domains.scanner.scanner_task_flush import flush_thumbnail_tasks as _flush_thumbnail_tasks_impl
from backend.app.domains.scanner.scanner_thumbnail_backfill import (
    backfill_missing_thumbnails as _backfill_missing_thumbnails_impl,
    backfill_missing_thumbnails_parallel as _backfill_missing_thumbnails_parallel_impl,
)
from backend.app.infrastructure.vector_store import InMemoryVectorStore, QdrantVectorStore
from backend.app.workflow_context import ScanWorkflowContext


def scan_root(
    conn,
    *,
    root_id: str,
    root_path: Path,
    sidecar_path: Path,
    vector_store: InMemoryVectorStore | QdrantVectorStore,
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
    index_file_func: Callable[..., FileIndexResult] = _index_file_impl,
    flush_thumbnail_tasks: Callable[..., None] = _flush_thumbnail_tasks_impl,
    flush_embedding_tasks: Callable[..., set[str]] = _flush_embedding_tasks_impl,
) -> dict[str, Any]:
    return _scan_root_impl(
        conn,
        root_id=root_id,
        root_path=root_path,
        sidecar_path=sidecar_path,
        vector_store=vector_store,
        embedder=embedder,
        qdrant_collection=qdrant_collection,
        vector_dim=vector_dim,
        exiftool_path=exiftool_path,
        embedding_batch_size=embedding_batch_size,
        thumbnail_workers=thumbnail_workers,
        raw_full_decode_fallback=raw_full_decode_fallback,
        generate_thumbnails=generate_thumbnails,
        generate_embeddings=generate_embeddings,
        job_id=job_id,
        extract_file_metadata=extract_file_metadata,
        include_jpegs=include_jpegs,
        allowed_relative_paths=allowed_relative_paths,
        index_file_func=index_file_func,
        flush_thumbnail_tasks=flush_thumbnail_tasks,
        flush_embedding_tasks=flush_embedding_tasks,
    )


def scan_root_with_context(
    conn,
    context: ScanWorkflowContext,
    *,
    generate_thumbnails: bool = True,
    generate_embeddings: bool = True,
    job_id: str | None = None,
    extract_file_metadata: bool = True,
    include_jpegs: bool = True,
    allowed_relative_paths: set[str] | list[str] | None = None,
    scan_root_func: Callable[..., dict[str, Any]] = scan_root,
) -> dict[str, Any]:
    return scan_root_func(
        conn,
        root_id=context.root_id,
        root_path=context.root_path,
        sidecar_path=context.sidecar_path,
        vector_store=context.vector_store,
        embedder=context.embedder,
        qdrant_collection=context.qdrant_collection,
        vector_dim=context.vector_dim,
        exiftool_path=context.exiftool_path,
        embedding_batch_size=context.embedding_batch_size,
        thumbnail_workers=context.thumbnail_workers,
        raw_full_decode_fallback=context.raw_full_decode_fallback,
        generate_thumbnails=generate_thumbnails,
        generate_embeddings=generate_embeddings,
        job_id=job_id,
        extract_file_metadata=extract_file_metadata,
        include_jpegs=include_jpegs,
        allowed_relative_paths=allowed_relative_paths,
    )


def backfill_missing_thumbnails(
    conn,
    *,
    root_id: str,
    root_path: Path,
    sidecar_path: Path,
    limit: int | None = None,
    folder_path: str | None = None,
    thumbnail_workers: int = 4,
    raw_full_decode_fallback: bool = True,
    maybe_write_thumbnail: Callable[..., bool],
) -> dict[str, Any]:
    return _backfill_missing_thumbnails_impl(
        conn,
        root_id=root_id,
        root_path=root_path,
        sidecar_path=sidecar_path,
        limit=limit,
        folder_path=folder_path,
        thumbnail_workers=thumbnail_workers,
        raw_full_decode_fallback=raw_full_decode_fallback,
        maybe_write_thumbnail=maybe_write_thumbnail,
    )


def backfill_missing_thumbnails_parallel(
    conn,
    *,
    root_id: str,
    root_path: Path,
    sidecar_path: Path,
    limit: int | None = None,
    folder_path: str | None = None,
    priority_asset_ids: list[str] | None = None,
    allowed_asset_ids: list[str] | set[str] | None = None,
    thumbnail_workers: int = 4,
    thumbnail_item_timeout_seconds: float | None = None,
    raw_full_decode_fallback: bool = True,
    job_id: str | None = None,
    build_thumbnail_results: Callable[..., Iterator[ThumbnailResult]],
    write_thumbnail_artifact: Callable[..., str],
) -> dict[str, Any]:
    return _backfill_missing_thumbnails_parallel_impl(
        conn,
        root_id=root_id,
        root_path=root_path,
        sidecar_path=sidecar_path,
        limit=limit,
        folder_path=folder_path,
        priority_asset_ids=priority_asset_ids,
        allowed_asset_ids=allowed_asset_ids,
        thumbnail_workers=thumbnail_workers,
        thumbnail_item_timeout_seconds=thumbnail_item_timeout_seconds,
        raw_full_decode_fallback=raw_full_decode_fallback,
        job_id=job_id,
        build_thumbnail_results=build_thumbnail_results,
        write_thumbnail_artifact=write_thumbnail_artifact,
    )


def backfill_metadata(
    conn,
    *,
    root_id: str,
    root_path: Path,
    exiftool_path: Path | None = None,
    limit: int | None = None,
    folder_path: str | None = None,
    allowed_asset_ids: list[str] | set[str] | None = None,
    job_id: str | None = None,
    metadata_workers: int = 1,
    extract_metadata_func: Callable[..., tuple[dict[str, str], str | None]] = extract_metadata,
) -> dict[str, Any]:
    return _backfill_metadata_impl(
        conn,
        root_id=root_id,
        root_path=root_path,
        exiftool_path=exiftool_path,
        limit=limit,
        folder_path=folder_path,
        allowed_asset_ids=allowed_asset_ids,
        job_id=job_id,
        metadata_workers=metadata_workers,
        extract_metadata_func=extract_metadata_func,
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
    thumbnail_bytes_with_method: Callable[..., tuple[bytes | None, str | None]],
) -> dict[str, Any]:
    return _backfill_missing_embeddings_impl(
        conn,
        root_id=root_id,
        root_path=root_path,
        sidecar_path=sidecar_path,
        vector_store=vector_store,
        embedder=embedder,
        qdrant_collection=qdrant_collection,
        vector_dim=vector_dim,
        embedding_batch_size=embedding_batch_size,
        thumbnail_workers=thumbnail_workers,
        raw_full_decode_fallback=raw_full_decode_fallback,
        limit=limit,
        folder_path=folder_path,
        priority_asset_ids=priority_asset_ids,
        allowed_asset_ids=allowed_asset_ids,
        job_id=job_id,
        thumbnail_bytes_with_method=thumbnail_bytes_with_method,
    )


def backfill_missing_embeddings_with_context(
    conn,
    context: ScanWorkflowContext,
    *,
    limit: int | None = None,
    folder_path: str | None = None,
    priority_asset_ids: list[str] | None = None,
    allowed_asset_ids: list[str] | set[str] | None = None,
    job_id: str | None = None,
    backfill_embeddings_func: Callable[..., dict[str, Any]] = backfill_missing_embeddings,
) -> dict[str, Any]:
    return backfill_embeddings_func(
        conn,
        root_id=context.root_id,
        root_path=context.root_path,
        sidecar_path=context.sidecar_path,
        vector_store=context.vector_store,
        embedder=context.embedder,
        qdrant_collection=context.qdrant_collection,
        vector_dim=context.vector_dim,
        embedding_batch_size=context.embedding_batch_size,
        thumbnail_workers=context.thumbnail_workers,
        raw_full_decode_fallback=context.raw_full_decode_fallback,
        limit=limit,
        folder_path=folder_path,
        priority_asset_ids=priority_asset_ids,
        allowed_asset_ids=allowed_asset_ids,
        job_id=job_id,
    )


def index_file(
    conn,
    *,
    root_id: str,
    root_path: Path,
    sidecar_path: Path,
    file_path: Path,
    media_type: str,
    vector_store: InMemoryVectorStore | QdrantVectorStore,
    embedder,
    qdrant_collection: str,
    vector_dim: int,
    exiftool_path: Path | None = None,
    generate_thumbnails: bool = True,
    generate_embeddings: bool = True,
    extract_file_metadata: bool = True,
    extract_metadata_func: Callable[..., tuple[dict[str, str], str | None]] = extract_metadata,
) -> FileIndexResult:
    return _index_file_impl(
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
        extract_metadata_func=extract_metadata_func,
    )


def flush_embedding_tasks(
    conn,
    tasks: list[EmbeddingTask],
    *,
    vector_store: InMemoryVectorStore | QdrantVectorStore,
    embedder,
    qdrant_collection: str,
    sidecar_path: Path,
    stats: ScanStats,
    write_embedding_batch: Callable[..., None] = _write_embedding_batch,
    mark_asset_failed_func: Callable[..., None] = mark_asset_failed,
) -> set[str]:
    return _flush_embedding_tasks_impl(
        conn,
        tasks,
        vector_store=vector_store,
        embedder=embedder,
        qdrant_collection=qdrant_collection,
        sidecar_path=sidecar_path,
        stats=stats,
        write_embedding_batch=write_embedding_batch,
        mark_asset_failed=mark_asset_failed_func,
    )


def flush_thumbnail_tasks(
    conn,
    tasks: list[ThumbnailTask],
    *,
    sidecar_path: Path,
    stats: ScanStats,
    workers: int,
    raw_full_decode_fallback: bool,
    build_thumbnail_results: Callable[..., Iterator[ThumbnailResult]],
    write_thumbnail_artifact: Callable[..., str],
    mark_asset_thumbnail_failed_func: Callable[..., None] = mark_asset_thumbnail_failed,
) -> None:
    _flush_thumbnail_tasks_impl(
        conn,
        tasks,
        sidecar_path=sidecar_path,
        stats=stats,
        workers=workers,
        raw_full_decode_fallback=raw_full_decode_fallback,
        build_thumbnail_results=build_thumbnail_results,
        write_thumbnail_artifact=write_thumbnail_artifact,
        mark_asset_thumbnail_failed=mark_asset_thumbnail_failed_func,
    )
