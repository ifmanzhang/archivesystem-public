from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import sqlite3
from typing import Any, Callable

from backend.app.core.config import Settings
from backend.app.core.ids import new_id
from backend.app.domains.assets.image_clusters import (
    ImageClusterScopeRequest,
    collect_active_image_embeddings,
    collect_image_cluster_scope,
    image_cluster_scope_hash,
)
from backend.app.domains.assets.image_cluster_service_helpers import (
    _result_progress,
    _scope_label_from_request,
    _similarity_progress,
    _vector_feature_counts,
)
from backend.app.domains.assets.image_cluster_repository import create_run_from_result
from backend.app.domains.assets.image_cluster_result_store import image_cluster_result_path
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.infrastructure.sqlite.transactions import transaction


class _PreparedImageClusterResult(RuntimeError):
    pass


class _ImageClusterCompletionSuperseded(RuntimeError):
    pass


@dataclass(frozen=True)
class ImageClusterScopeState:
    assets: list[dict[str, Any]]
    feature_counts: dict[str, int]
    scope_hash: str
    scope_label: str


def load_image_cluster_scope_state(
    conn: sqlite3.Connection,
    request: ImageClusterScopeRequest,
    *,
    settings: Settings,
    model_id: str,
) -> ImageClusterScopeState:
    assets = collect_image_cluster_scope(
        conn,
        request,
        model_id=model_id,
        qdrant_collection=settings.qdrant_collection,
    )
    feature_counts = _vector_feature_counts(
        conn,
        assets,
        primary_model_id=model_id,
        primary_collection=settings.qdrant_collection,
        settings=settings,
    )
    scope_hash = image_cluster_scope_hash(
        request,
        assets,
        model_id=model_id,
        qdrant_collection=settings.qdrant_collection,
    )
    return ImageClusterScopeState(
        assets=assets,
        feature_counts=feature_counts,
        scope_hash=scope_hash,
        scope_label=_scope_label_from_request(conn, request, total_images=len(assets)),
    )


def load_image_cluster_embedding_rows(
    conn: sqlite3.Connection,
    assets: list[dict[str, Any]],
    *,
    settings: Settings,
    model_id: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    embeddings, _missing_assets = collect_active_image_embeddings(
        conn,
        assets,
        model_id=model_id,
        qdrant_collection=settings.qdrant_collection,
    )
    dinov2_embeddings: list[dict[str, Any]] = []
    if settings.dinov2_enabled:
        dinov2_embeddings, _missing_dinov2_assets = collect_active_image_embeddings(
            conn,
            assets,
            model_id=settings.dinov2_model_id,
            qdrant_collection=settings.dinov2_qdrant_collection,
        )
    return embeddings, dinov2_embeddings


def image_cluster_scope_loading_progress(
    request: ImageClusterScopeRequest,
    state: ImageClusterScopeState,
    *,
    dinov2_enabled: bool,
) -> dict[str, Any]:
    return {
        "scope_hash": state.scope_hash,
        "scope_label": state.scope_label,
        "tightness": request.tightness,
        **_similarity_progress(
            request,
            vector_feature_counts=state.feature_counts,
            total_images=len(state.assets),
            dinov2_enabled=dinov2_enabled,
        ),
        "target_folder_path": request.folder_path or "",
        "phase": "scope_loading",
        "phase_label": "正在收集当前范围",
        "processed": 0,
        "total": len(state.assets),
        "total_images": len(state.assets),
    }


def image_cluster_vector_loading_progress(
    request: ImageClusterScopeRequest,
    state: ImageClusterScopeState,
    *,
    embeddings: list[dict[str, Any]],
    dinov2_enabled: bool,
) -> dict[str, Any]:
    return {
        "scope_hash": state.scope_hash,
        "scope_label": state.scope_label,
        "tightness": request.tightness,
        **_similarity_progress(
            request,
            vector_feature_counts=state.feature_counts,
            total_images=len(state.assets),
            dinov2_enabled=dinov2_enabled,
        ),
        "target_folder_path": request.folder_path or "",
        "phase": "vector_loading",
        "phase_label": "正在读取图像向量",
        "total_images": len(state.assets),
        "embedding_rows": len(embeddings),
    }


def image_cluster_compute_progress_base(
    request: ImageClusterScopeRequest,
    state: ImageClusterScopeState,
    *,
    feature_counts: dict[str, int],
    vector_records: list[Any],
    vector_count: int | None = None,
    exact_limit: int,
    dinov2_enabled: bool,
) -> dict[str, Any]:
    resolved_vector_count = len(vector_records) if vector_count is None else max(0, int(vector_count))
    return {
        "scope_hash": state.scope_hash,
        "scope_label": state.scope_label,
        "tightness": request.tightness,
        **_similarity_progress(
            request,
            vector_feature_counts=feature_counts,
            total_images=len(state.assets),
            dinov2_enabled=dinov2_enabled,
        ),
        "target_folder_path": request.folder_path or "",
        "total_images": len(state.assets),
        "vector_images": resolved_vector_count,
        "missing_vectors": max(0, len(state.assets) - resolved_vector_count),
        "algorithm_mode": "exact" if len(state.assets) <= exact_limit else "approx",
    }


def complete_image_cluster_job(
    conn: sqlite3.Connection,
    *,
    job_id: str,
    result: dict[str, Any],
    result_path: str,
) -> bool:
    progress = _result_progress(result, result_path)
    skipped = int(result.get("missing_vectors", 0)) + int(result.get("singleton_images", 0))
    runtime = JobRuntimeService(conn)
    finished = runtime.finish_job(
        job_id,
        status="completed",
        phase="result_ready",
        actor="image-cluster-worker",
    )
    if finished["status"] != "completed":
        return False
    runtime.set_job_counts(
        job_id,
        total_items=int(result.get("total_images", 0)),
        # A completed cluster job has classified every scoped image: images
        # without a usable vector and singleton vectors are skipped outcomes,
        # not unprocessed work.
        processed_items=int(result.get("total_images", 0)),
        success_items=int(result.get("clustered_images", 0)),
        failed_items=0,
        skipped_items=skipped,
        progress=progress,
    )
    runtime.set_job_artifacts(job_id, result_path=result_path, actor="image-cluster-worker")
    return True


def publish_image_cluster_result(
    conn: sqlite3.Connection,
    *,
    temp_dir: Path,
    job_id: str,
    result: dict[str, Any],
    write_result: Callable[[Path, dict[str, Any]], Path],
) -> bool:
    """Publish canonical JSON with the database as its visibility gate.

    A rolled-back preparation pass canonicalizes run/group identifiers. The
    potentially large JSON write then happens without SQLite's writer lock;
    the final transaction repeats deterministic persistence and only performs
    an atomic rename of the completed staging file.
    """

    if not _prepare_image_cluster_result(conn, job_id=job_id, result=result):
        _finish_superseding_cancel(conn, job_id)
        return False

    staging_root = temp_dir / "image_cluster_staging" / job_id / new_id()
    staged_path: Path | None = None
    final_path = image_cluster_result_path(temp_dir, job_id)
    published = False
    try:
        staged_path = write_result(staging_root, result)
        final_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with transaction(conn, mode="IMMEDIATE"):
                job = JobRuntimeService(conn).get_job(job_id)
                if job["status"] not in {"running", "pausing", "paused"}:
                    raise _ImageClusterCompletionSuperseded()
                create_run_from_result(conn, result)
                staged_path.replace(final_path)
                published = True
                if not complete_image_cluster_job(
                    conn,
                    job_id=job_id,
                    result=result,
                    result_path=str(final_path),
                ):
                    raise _ImageClusterCompletionSuperseded()
        except _ImageClusterCompletionSuperseded:
            if published:
                _cleanup_published_result(conn, job_id=job_id, final_path=final_path)
            _finish_superseding_cancel(conn, job_id)
            return False
        except BaseException as primary_error:
            if published:
                try:
                    _cleanup_published_result(conn, job_id=job_id, final_path=final_path)
                except BaseException as cleanup_error:
                    primary_error.add_note(f"Failed to clean an unpublished image-cluster result: {cleanup_error!r}")
            raise
        return True
    finally:
        if staged_path is not None:
            staged_path.unlink(missing_ok=True)
        shutil.rmtree(staging_root, ignore_errors=True)


def _prepare_image_cluster_result(conn: sqlite3.Connection, *, job_id: str, result: dict[str, Any]) -> bool:
    try:
        with transaction(conn, mode="IMMEDIATE"):
            job = JobRuntimeService(conn).get_job(job_id)
            if job["status"] not in {"running", "pausing", "paused"}:
                return False
            create_run_from_result(conn, result)
            raise _PreparedImageClusterResult()
    except _PreparedImageClusterResult as prepared:
        if prepared.__cause__ is not None:
            raise
        return True


def _finish_superseding_cancel(conn: sqlite3.Connection, job_id: str) -> None:
    with transaction(conn, mode="IMMEDIATE"):
        runtime = JobRuntimeService(conn)
        job = runtime.get_job(job_id)
        if job["status"] == "cancelling":
            runtime.finish_job(job_id, status="cancelled", phase="cancelled", actor="image-cluster-worker")


def _cleanup_published_result(conn: sqlite3.Connection, *, job_id: str, final_path: Path) -> None:
    """Delete only when no committed winner exposes this deterministic path."""

    with transaction(conn, mode="IMMEDIATE"):
        job = JobRuntimeService(conn).get_job(job_id)
        committed_winner = job["status"] == "completed" and job.get("result_path") == str(final_path)
        if not committed_winner:
            final_path.unlink(missing_ok=True)
