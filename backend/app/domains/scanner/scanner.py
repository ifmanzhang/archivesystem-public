from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

from backend.app.domains.thumbnails.derivatives import (
    FullPreviewResult,
    full_preview_bytes as _full_preview_bytes_impl,
    full_preview_result as _full_preview_result_impl,
    is_valid_jpeg_bytes as _is_valid_jpeg_bytes_impl,
    load_rawpy as _load_rawpy_impl,
    thumbnail_bytes as _thumbnail_bytes_impl,
    thumbnail_bytes_with_method as _thumbnail_bytes_with_method_impl,
    write_full_preview_artifact as _write_full_preview_artifact_impl,
)
from backend.app.infrastructure.exiftool.metadata import extract_metadata
from backend.app.domains.scanner.scanner_models import EmbeddingTask, FileIndexResult, ScanStats, ThumbnailResult, ThumbnailTask
from backend.app.domains.scanner.scanner_public_workflows import (
    backfill_metadata as _backfill_metadata_entry,
    backfill_missing_embeddings as _backfill_missing_embeddings_entry,
    backfill_missing_embeddings_with_context as _backfill_missing_embeddings_with_context_entry,
    backfill_missing_thumbnails as _backfill_missing_thumbnails_entry,
    backfill_missing_thumbnails_parallel as _backfill_missing_thumbnails_parallel_entry,
    flush_embedding_tasks as _flush_embedding_tasks_entry,
    flush_thumbnail_tasks as _flush_thumbnail_tasks_entry,
    index_file as _index_file_entry,
    scan_root as _scan_root_entry,
    scan_root_with_context as _scan_root_with_context_entry,
)
from backend.app.domains.scanner.scanner_thumbnail_pipeline import build_thumbnail_results as _build_thumbnail_results_impl
from backend.app.domains.scanner.scanner_thumbnails import write_thumbnail_artifact as _write_thumbnail_artifact_impl
from backend.app.infrastructure.vector_store import InMemoryVectorStore, QdrantVectorStore
from backend.app.workflow_context import ScanWorkflowContext

__all__ = (
    "scan_root",
    "scan_root_with_context",
    "backfill_missing_thumbnails",
    "backfill_missing_thumbnails_parallel",
    "backfill_metadata",
    "backfill_missing_embeddings",
    "backfill_missing_embeddings_with_context",
    "index_file",
    "full_preview_bytes",
    "full_preview_result",
    "write_full_preview_artifact",
)


def scan_root(conn, **kwargs) -> dict[str, Any]:
    return _scan_root_entry(
        conn,
        **kwargs,
        index_file_func=index_file,
        flush_thumbnail_tasks=_flush_thumbnail_tasks,
        flush_embedding_tasks=_flush_embedding_tasks,
    )


def scan_root_with_context(conn, context: ScanWorkflowContext, **kwargs) -> dict[str, Any]:
    return _scan_root_with_context_entry(conn, context, **kwargs, scan_root_func=scan_root)


def backfill_missing_thumbnails(conn, **kwargs) -> dict[str, Any]:
    return _backfill_missing_thumbnails_entry(conn, **kwargs, maybe_write_thumbnail=_maybe_write_thumbnail)


def backfill_missing_thumbnails_parallel(conn, **kwargs) -> dict[str, Any]:
    return _backfill_missing_thumbnails_parallel_entry(
        conn,
        **kwargs,
        build_thumbnail_results=_build_thumbnail_results,
        write_thumbnail_artifact=_write_thumbnail_artifact,
    )


def backfill_metadata(conn, **kwargs) -> dict[str, Any]:
    return _backfill_metadata_entry(conn, **kwargs, extract_metadata_func=extract_metadata)


def backfill_missing_embeddings(conn, **kwargs) -> dict[str, Any]:
    return _backfill_missing_embeddings_entry(conn, **kwargs, thumbnail_bytes_with_method=_thumbnail_bytes_with_method)


def backfill_missing_embeddings_with_context(conn, context: ScanWorkflowContext, **kwargs) -> dict[str, Any]:
    return _backfill_missing_embeddings_with_context_entry(
        conn,
        context,
        **kwargs,
        backfill_embeddings_func=backfill_missing_embeddings,
    )


def index_file(conn, **kwargs) -> FileIndexResult:
    return _index_file_entry(conn, **kwargs, extract_metadata_func=extract_metadata)


def _flush_embedding_tasks(
    conn,
    tasks: list[EmbeddingTask],
    *,
    vector_store: InMemoryVectorStore | QdrantVectorStore,
    embedder,
    qdrant_collection: str,
    sidecar_path: Path,
    stats: ScanStats,
) -> set[str]:
    return _flush_embedding_tasks_entry(
        conn,
        tasks,
        vector_store=vector_store,
        embedder=embedder,
        qdrant_collection=qdrant_collection,
        sidecar_path=sidecar_path,
        stats=stats,
    )


def _flush_thumbnail_tasks(
    conn,
    tasks: list[ThumbnailTask],
    *,
    sidecar_path: Path,
    stats: ScanStats,
    workers: int,
    raw_full_decode_fallback: bool,
) -> None:
    _flush_thumbnail_tasks_entry(
        conn,
        tasks,
        sidecar_path=sidecar_path,
        stats=stats,
        workers=workers,
        raw_full_decode_fallback=raw_full_decode_fallback,
        build_thumbnail_results=_build_thumbnail_results,
        write_thumbnail_artifact=_write_thumbnail_artifact,
    )


def _build_thumbnail_results(
    tasks: list[ThumbnailTask],
    *,
    workers: int,
    item_timeout_seconds: float | None = None,
    raw_full_decode_fallback: bool,
    on_wait=None,
) -> Iterator[ThumbnailResult]:
    return _build_thumbnail_results_impl(
        tasks,
        workers=workers,
        item_timeout_seconds=item_timeout_seconds,
        raw_full_decode_fallback=raw_full_decode_fallback,
        thumbnail_bytes_with_method=_thumbnail_bytes_with_method,
        on_wait=on_wait,
    )


def _write_thumbnail_artifact(
    conn,
    asset_id: str,
    thumbnail: bytes,
    sidecar_path: Path,
    *,
    commit: bool = True,
    generation_method: str | None = None,
) -> str:
    return _write_thumbnail_artifact_impl(
        conn,
        asset_id,
        thumbnail,
        sidecar_path,
        is_valid_jpeg=_is_valid_jpeg_bytes_impl,
        commit=commit,
        generation_method=generation_method,
    )


def _maybe_write_thumbnail(conn, asset_id: str, file_path: Path, sidecar_path: Path) -> bool:
    thumbnail, method = _thumbnail_bytes_with_method(file_path)
    if thumbnail is None:
        return False
    _write_thumbnail_artifact(conn, asset_id, thumbnail, sidecar_path, generation_method=method)
    return True


def _thumbnail_bytes(file_path: Path, *, raw_full_decode_fallback: bool = True) -> bytes | None:
    return _thumbnail_bytes_impl(file_path, raw_full_decode_fallback=raw_full_decode_fallback, rawpy_loader=_load_rawpy)


def _thumbnail_bytes_with_method(file_path: Path, *, raw_full_decode_fallback: bool = True) -> tuple[bytes | None, str | None]:
    return _thumbnail_bytes_with_method_impl(file_path, raw_full_decode_fallback=raw_full_decode_fallback, rawpy_loader=_load_rawpy)


def full_preview_bytes(file_path: Path, *, raw_full_decode_fallback: bool = True) -> bytes | None:
    return _full_preview_bytes_impl(file_path, raw_full_decode_fallback=raw_full_decode_fallback, rawpy_loader=_load_rawpy)


def full_preview_result(
    file_path: Path,
    *,
    raw_full_decode_fallback: bool = True,
    force_raw_full_decode: bool = False,
) -> FullPreviewResult | None:
    return _full_preview_result_impl(
        file_path,
        raw_full_decode_fallback=raw_full_decode_fallback,
        force_raw_full_decode=force_raw_full_decode,
        rawpy_loader=_load_rawpy,
    )


def write_full_preview_artifact(
    conn,
    asset_id: str,
    preview: bytes,
    sidecar_path: Path,
    *,
    generation_method: str | None = None,
    width: int | None = None,
    height: int | None = None,
) -> str:
    return _write_full_preview_artifact_impl(
        conn,
        asset_id,
        preview,
        sidecar_path,
        generation_method=generation_method,
        width=width,
        height=height,
    )


def _load_rawpy():
    return _load_rawpy_impl()
