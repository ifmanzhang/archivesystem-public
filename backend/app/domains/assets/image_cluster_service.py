from __future__ import annotations

from datetime import datetime, timezone
import sqlite3
import threading
from typing import Any, Callable

from backend.app.core.config import Settings
from backend.app.core.background_work import schedule_background_work
from backend.app.core.errors import NotFoundError
from backend.app.domains.assets.asset_service import AssetService
from backend.app.domains.assets.image_clusters import (
    EXACT_CLUSTER_LIMIT,
    ImageClusterScopeRequest,
    build_image_cluster_result,
    image_cluster_feature_availability,
    read_image_cluster_result,
    write_image_cluster_result,
)
from backend.app.domains.assets.image_cluster_features import (
    build_temporary_image_cluster_features,
    temporary_feature_counts,
)
from backend.app.domains.assets.image_cluster_large_scope import project_large_scope_vector_batch
from backend.app.domains.assets.image_cluster_query_batches import iter_image_cluster_query_batches
from backend.app.domains.assets.catalog_service import (
    bulk_add_to_collection,
    bulk_update_asset_tags,
    create_collection_with_items,
)
from backend.app.domains.assets.image_cluster_repository import (
    apply_decisions_to_run,
    get_group as persisted_cluster_group,
    get_run as persisted_cluster_run,
    get_run_by_job_id,
    group_explanation,
    group_member_ids,
    list_groups as persisted_cluster_groups,
    overlay_group_state_on_result,
    record_group_decision,
    record_pair_decision,
    result_payload_for_run,
    write_action_batch,
)
from backend.app.domains.assets.image_cluster_service_pages import (
    image_cluster_group_page,
    image_cluster_singletons_page,
)
from backend.app.infrastructure.sqlite.transactions import transaction
from backend.app.infrastructure.sqlite.database import connect_database, init_schema
from backend.app.domains.assets.image_cluster_service_responses import (
    image_cluster_group_response,
    image_cluster_groups_response,
    image_cluster_result_response,
)
from backend.app.domains.assets.image_cluster_service_run import (
    image_cluster_compute_progress_base,
    image_cluster_scope_loading_progress,
    image_cluster_vector_loading_progress,
    load_image_cluster_embedding_rows,
    load_image_cluster_scope_state,
    publish_image_cluster_result,
)
from backend.app.domains.jobs.job_manager import JobManager
from backend.app.domains.jobs.job_repository import JobRepository
from backend.app.domains.jobs.runtime import TERMINAL_JOB_STATUSES, JobRuntimeService
from backend.app.domains.assets.image_cluster_service_helpers import (
    _cluster_phase_label,
    _decode_progress,
    _feature_vectors_by_asset,
    _heartbeat,
    _job_has_result,
    _job_response,
    _scope_request_from_payload,
)
from backend.app.domains.jobs.job_stale_policies import (
    IMAGE_CLUSTER_JOB_TYPE,
    IMAGE_CLUSTER_STALE_ERROR,
    IMAGE_CLUSTER_STALE_MINUTES,
)


class ImageClusterConflictError(RuntimeError):
    """Raised when a root already has a different image-cluster task running."""


class _ImageClusterJobCancelled(RuntimeError):
    pass


def _retrieve_projected_feature_vectors(
    vector_store: Any,
    collection: str,
    embedding_rows: list[dict[str, Any]],
    *,
    feature_id: str,
    batch_size: int = 256,
) -> tuple[dict[str, Any], list[str]]:
    """Retrieve one bounded batch at a time and discard high-dimensional lists immediately."""

    dimension_counts: dict[int, int] = {}
    for row in embedding_rows:
        try:
            dimension = int(row.get("vector_dim") or 0)
        except (TypeError, ValueError):
            dimension = 0
        if dimension > 0:
            dimension_counts[dimension] = dimension_counts.get(dimension, 0) + 1
    if not dimension_counts:
        return {}, [f"{feature_id} 向量缺少有效维度记录，已跳过大范围向量读取。"]
    expected_dim = max(dimension_counts, key=lambda dimension: (dimension_counts[dimension], dimension))
    compatible: list[dict[str, Any]] = []
    for row in embedding_rows:
        try:
            dimension = int(row.get("vector_dim") or 0)
        except (TypeError, ValueError, OverflowError):
            dimension = 0
        if dimension == expected_dim:
            compatible.append(row)
    output: dict[str, Any] = {}
    unreadable = 0
    safe_batch_size = max(1, int(batch_size))
    for start in range(0, len(compatible), safe_batch_size):
        batch = compatible[start : start + safe_batch_size]
        records = vector_store.retrieve_vectors(collection, [str(row["embedding_id"]) for row in batch])
        record_by_id = {str(record.embedding_id): record for record in records}
        valid: list[tuple[dict[str, Any], Any]] = []
        for row in batch:
            record = record_by_id.get(str(row["embedding_id"]))
            vector = getattr(record, "vector", None) if record is not None else None
            try:
                vector_length = len(vector) if vector is not None else 0
            except TypeError:
                vector_length = 0
            if vector_length != expected_dim:
                unreadable += 1
                continue
            valid.append((row, vector))
        projected = project_large_scope_vector_batch([vector for _row, vector in valid], feature_id=feature_id)
        for (row, _vector), projected_vector in zip(valid, projected, strict=True):
            output[str(row["asset_id"])] = projected_vector.copy()

    warnings: list[str] = []
    dimension_mismatch = len(embedding_rows) - len(compatible)
    if unreadable:
        warnings.append(f"{feature_id} 有 {unreadable} 个向量点不可读取，已在大范围分块路径中跳过。")
    if dimension_mismatch:
        warnings.append(f"{feature_id} 有 {dimension_mismatch} 个向量维度不一致，已在大范围分块路径中跳过。")
    return output, warnings


class ImageClusterApiService:
    def __init__(
        self,
        *,
        settings: Settings,
        lock: threading.RLock,
        require_conn: Callable[[], sqlite3.Connection],
        read_conn: Callable[[], sqlite3.Connection],
        vector_store: Any,
        embedder: Any,
        asset_service: AssetService,
    ) -> None:
        self.settings = settings
        self._lock = lock
        self.require_conn = require_conn
        self._read_conn = read_conn
        self.vector_store = vector_store
        self.embedder = embedder
        self.asset_service = asset_service

    def create_job(self, payload: Any, run_detached: Callable[[str, Callable[[], None]], None]) -> dict[str, Any]:
        request = _scope_request_from_payload(payload)
        if request.large_scope_policy == "cancel":
            raise ValueError("cancel 仅表示放弃大范围确认，不能用于创建聚类任务")
        with self._lock:
            conn = self.require_conn()
            repository = JobRepository(conn)
            if not repository.root_exists_for_jobs(request.root_id):
                raise NotFoundError("素材库不存在")
            with transaction(conn, mode="IMMEDIATE"):
                repository.expire_stale_created_jobs(request.root_id)
                self._fail_stale_image_cluster_jobs(conn)
            scope_state = load_image_cluster_scope_state(
                conn,
                request,
                settings=self.settings,
                model_id=self.embedder.model_id,
            )
            active = self._active_root_job(conn, request.root_id)
            if active:
                progress = _decode_progress(active)
                if progress.get("scope_hash") == scope_state.scope_hash and progress.get("tightness") == request.tightness:
                    return _job_response(active, progress=progress)
                raise ImageClusterConflictError("当前根目录已有聚类分析在运行")
            progress = image_cluster_scope_loading_progress(
                request,
                scope_state,
                dinov2_enabled=self.settings.dinov2_enabled,
            )
            with transaction(conn, mode="IMMEDIATE"):
                job = repository.create_scan_job(
                    root_id=request.root_id,
                    job_type=IMAGE_CLUSTER_JOB_TYPE,
                    phase="scope_loading",
                    progress=progress,
                )

        def run_cluster() -> None:
            try:
                self.run_job(job["job_id"], request)
            except Exception as exc:
                self.mark_failed(job["job_id"], exc)
                raise

        schedule_background_work(
            run_detached,
            "image-cluster",
            run_cluster,
            on_schedule_error=lambda exc: self.mark_failed(job["job_id"], exc),
        )
        return _job_response(job, progress=progress)

    def run_job(self, job_id: str, request: ImageClusterScopeRequest) -> None:
        conn = connect_database(self.settings.db_path)
        try:
            init_schema(conn)
            self._run_job_with_connection(conn, job_id, request)
        finally:
            conn.close()

    def _run_job_with_connection(
        self,
        conn: sqlite3.Connection,
        job_id: str,
        request: ImageClusterScopeRequest,
    ) -> None:
        embeddings: list[dict[str, Any]]
        dinov2_embeddings: list[dict[str, Any]] = []
        if self._cancelled(conn, job_id, "scope_loading"):
            return
        if not self._mark_running(conn, job_id, "scope_loading"):
            return
        scope_state = load_image_cluster_scope_state(
            conn,
            request,
            settings=self.settings,
            model_id=self.embedder.model_id,
        )
        feature_counts = dict(scope_state.feature_counts)
        if self._cancelled(conn, job_id, "scope_loading"):
            return
        embeddings, dinov2_embeddings = load_image_cluster_embedding_rows(
            conn,
            scope_state.assets,
            settings=self.settings,
            model_id=self.embedder.model_id,
        )
        _heartbeat(
            conn,
            job_id,
            phase="vector_loading",
            total=len(scope_state.assets),
            processed=0,
            progress=image_cluster_vector_loading_progress(
                request,
                scope_state,
                embeddings=embeddings,
                dinov2_enabled=self.settings.dinov2_enabled,
            ),
        )
        conn.commit()

        large_scope = len(scope_state.assets) > EXACT_CLUSTER_LIMIT
        vector_load_warnings: list[str] = []
        feature_vectors_by_id: dict[str, dict[str, Any]] = {}
        if large_scope:
            openclip_vectors, openclip_warnings = _retrieve_projected_feature_vectors(
                self.vector_store,
                self.settings.qdrant_collection,
                embeddings,
                feature_id="openclip",
            )
            feature_vectors_by_id["openclip"] = openclip_vectors
            vector_load_warnings.extend(openclip_warnings)
            vector_records: list[Any] = []
            vector_count = len(openclip_vectors)
            feature_counts["openclip"] = vector_count
            if self.settings.dinov2_enabled and dinov2_embeddings:
                dinov2_vectors, dinov2_warnings = _retrieve_projected_feature_vectors(
                    self.vector_store,
                    self.settings.dinov2_qdrant_collection,
                    dinov2_embeddings,
                    feature_id="dinov2",
                )
                feature_vectors_by_id["dinov2"] = dinov2_vectors
                vector_load_warnings.extend(dinov2_warnings)
                feature_counts["dinov2"] = len(dinov2_vectors)
        else:
            vector_records = self.vector_store.retrieve_vectors(
                self.settings.qdrant_collection,
                [str(row["embedding_id"]) for row in embeddings],
            )
            vector_count = len(vector_records)
            if self.settings.dinov2_enabled and dinov2_embeddings:
                dinov2_records = self.vector_store.retrieve_vectors(
                    self.settings.dinov2_qdrant_collection,
                    [str(row["embedding_id"]) for row in dinov2_embeddings],
                )
                feature_vectors_by_id["dinov2"] = _feature_vectors_by_asset(dinov2_embeddings, dinov2_records)
        temporary_features: dict[str, dict[str, Any]] = {}
        temporary_feature_error: str | None = None
        try:
            feature_conn = self._read_conn()
            try:
                temporary_features = build_temporary_image_cluster_features(
                    feature_conn,
                    scope_state.assets,
                    derived_dir=self.settings.derived_dir,
                )
            finally:
                feature_conn.close()
            feature_counts.update(temporary_feature_counts(temporary_features))
        except Exception as exc:
            temporary_feature_error = str(exc)

        if self._cancelled(conn, job_id, "vector_loading"):
            return
        progress_base = image_cluster_compute_progress_base(
            request,
            scope_state,
            feature_counts=feature_counts,
            vector_records=vector_records,
            vector_count=vector_count,
            exact_limit=EXACT_CLUSTER_LIMIT,
            dinov2_enabled=self.settings.dinov2_enabled,
        )
        algorithm_hint = str(progress_base["algorithm_mode"])
        _heartbeat(
            conn,
            job_id,
            phase="clustering_exact" if algorithm_hint == "exact" else "clustering_approx",
            total=len(scope_state.assets),
            processed=vector_count,
            progress={
                **progress_base,
                "phase": "clustering_exact" if algorithm_hint == "exact" else "clustering_approx",
                "phase_label": "正在计算相似簇",
            },
        )
        conn.commit()

        def report_cluster_progress(phase: str, processed: int, total: int, extra: dict[str, Any]) -> None:
            if self._cancelled(conn, job_id, phase):
                raise _ImageClusterJobCancelled()
            phase_label = str(extra.get("phase_label") or _cluster_phase_label(phase))
            _heartbeat(
                conn,
                job_id,
                phase=phase,
                total=total or len(scope_state.assets),
                processed=processed,
                progress={
                    **progress_base,
                    **extra,
                    "phase": phase,
                    "phase_label": phase_label,
                },
            )
            conn.commit()

        try:
            result = build_image_cluster_result(
                job_id=job_id,
                request=request,
                assets=scope_state.assets,
                embedding_rows=[] if large_scope else embeddings,
                vector_records=vector_records,
                model_id=self.embedder.model_id,
                qdrant_collection=self.settings.qdrant_collection,
                generated_at=datetime.now(timezone.utc).isoformat(),
                scope_label=scope_state.scope_label,
                feature_availability=image_cluster_feature_availability(
                    request,
                    vector_feature_counts=feature_counts,
                    total_images=len(scope_state.assets),
                    dinov2_enabled=self.settings.dinov2_enabled,
                ),
                feature_vectors_by_id=feature_vectors_by_id,
                temporary_feature_sets=temporary_features,
                progress_callback=report_cluster_progress,
            )
        except _ImageClusterJobCancelled:
            return
        if temporary_feature_error:
            result.setdefault("warnings", []).append(f"临时传统特征计算失败：{temporary_feature_error}")
        result.setdefault("warnings", []).extend(vector_load_warnings)
        if self._cancelled(conn, job_id, "result_ready"):
            return
        publish_image_cluster_result(
            conn,
            temp_dir=self.settings.temp_dir,
            job_id=job_id,
            result=result,
            write_result=write_image_cluster_result,
        )

    def get_result(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            conn = self.require_conn()
            self._fail_stale_image_cluster_jobs(conn)
            conn.commit()
        conn = self._read_conn()
        try:
            job = self._job_row(conn, job_id)
            progress = _decode_progress(job)
            result_ready = _job_has_result(job, progress)
            result = None
            if result_ready:
                try:
                    result = read_image_cluster_result(self.settings.temp_dir, job_id)
                    run_id = result.get("run_id") or progress.get("run_id")
                    if run_id:
                        overlay_group_state_on_result(conn, str(run_id), result)
                except FileNotFoundError:
                    run = get_run_by_job_id(conn, job_id)
                    if not run:
                        raise
                    result = result_payload_for_run(conn, str(run["run_id"]))
            return self._result_response(conn, job, progress, result)
        finally:
            conn.close()

    def get_group_page(self, job_id: str, cluster_id: str, *, page: int = 1, page_size: int = 80) -> dict[str, Any]:
        conn = self._read_conn()
        try:
            job = self._job_row(conn, job_id)
            progress = _decode_progress(job)
            if not _job_has_result(job, progress):
                raise NotFoundError("聚类结果尚未生成")
            try:
                result = read_image_cluster_result(self.settings.temp_dir, job_id)
            except FileNotFoundError:
                run = get_run_by_job_id(conn, job_id)
                if not run:
                    raise
                result = result_payload_for_run(conn, str(run["run_id"]))
            return image_cluster_group_page(
                job_id=job_id,
                result=result,
                cluster_id=cluster_id,
                page=page,
                page_size=page_size,
                load_assets=lambda asset_ids: self._asset_map(conn, asset_ids),
            )
        finally:
            conn.close()

    def get_singletons_page(self, job_id: str, *, page: int = 1, page_size: int = 80) -> dict[str, Any]:
        conn = self._read_conn()
        try:
            job = self._job_row(conn, job_id)
            progress = _decode_progress(job)
            if not _job_has_result(job, progress):
                raise NotFoundError("聚类结果尚未生成")
            try:
                result = read_image_cluster_result(self.settings.temp_dir, job_id)
            except FileNotFoundError:
                run = get_run_by_job_id(conn, job_id)
                if not run:
                    raise
                result = result_payload_for_run(conn, str(run["run_id"]))
            return image_cluster_singletons_page(
                job_id=job_id,
                result=result,
                page=page,
                page_size=page_size,
                load_assets=lambda asset_ids: self._asset_map(conn, asset_ids),
            )
        finally:
            conn.close()

    def get_run(self, run_id: str) -> dict[str, Any]:
        conn = self._read_conn()
        try:
            return persisted_cluster_run(conn, run_id)
        finally:
            conn.close()

    def list_run_groups(
        self,
        run_id: str,
        *,
        status: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        conn = self._read_conn()
        try:
            payload = persisted_cluster_groups(conn, run_id, status=status, page=page, page_size=page_size)
            payload["items"] = image_cluster_groups_response(
                list(payload["items"]),
                load_assets=lambda asset_ids: self._asset_map(conn, asset_ids),
            )
            return payload
        finally:
            conn.close()

    def get_run_group(self, run_id: str, group_id: str) -> dict[str, Any]:
        conn = self._read_conn()
        try:
            group = persisted_cluster_group(conn, run_id, group_id)
            return image_cluster_group_response(group, load_assets=lambda asset_ids: self._asset_map(conn, asset_ids))
        finally:
            conn.close()

    def get_group_explanation(self, run_id: str, group_id: str) -> dict[str, Any]:
        conn = self._read_conn()
        try:
            return group_explanation(conn, run_id, group_id)
        finally:
            conn.close()

    def set_group_decision(self, run_id: str, group_id: str, decision: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            conn = self.require_conn()
            payload = payload or {}
            if decision in {"cannot_link", "must_link"}:
                source_id = str(payload.get("source_asset_id") or "")
                target_id = str(payload.get("target_asset_id") or "")
                if not source_id or not target_id:
                    raise ValueError("pair decisions require source_asset_id and target_asset_id")
                response = record_pair_decision(
                    conn,
                    run_id=run_id,
                    group_id=group_id,
                    source_asset_id=source_id,
                    target_asset_id=target_id,
                    decision=decision,
                    payload=payload,
                )
                conn.commit()
                return response
            response = record_group_decision(conn, run_id=run_id, group_id=group_id, decision=decision, payload=payload)
            if response.get("group"):
                response["group"] = image_cluster_group_response(
                    response["group"],
                    load_assets=lambda asset_ids: self._asset_map(conn, asset_ids),
                )
            conn.commit()
            return response

    def bulk_group_decisions(
        self,
        run_id: str,
        group_ids: list[str],
        decision: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            conn = self.require_conn()
            run = persisted_cluster_run(conn, run_id)
            updated = 0
            failed: list[dict[str, str]] = []
            for group_id in [str(item) for item in group_ids if str(item)]:
                try:
                    record_group_decision(conn, run_id=run_id, group_id=group_id, decision=decision, payload=payload or {})
                    updated += 1
                except Exception as exc:
                    failed.append({"group_id": group_id, "error": str(exc)})
            status = "completed" if not failed else "partial" if updated else "failed"
            result = {"updated_count": updated, "failed": failed}
            batch = write_action_batch(
                conn,
                root_id=str(run["root_id"]),
                run_id=run_id,
                action=f"decision:{decision}",
                status=status,
                request={"group_ids": group_ids, "decision": decision, "payload": payload or {}},
                result=result,
            )
            conn.commit()
            return {
                "batch_id": batch["batch_id"],
                "run_id": run_id,
                "action": f"decision:{decision}",
                "status": status,
                "updated_count": updated,
                "failed": failed,
                "result": result,
            }

    def save_group_collection(
        self,
        run_id: str,
        group_id: str,
        *,
        mode: str,
        collection_name: str | None = None,
        collection_id: str | None = None,
        asset_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            conn = self.require_conn()
            run = persisted_cluster_run(conn, run_id)
            selected_asset_ids = group_member_ids(conn, run_id, group_id, asset_ids)
            if mode == "create":
                if not collection_name or not collection_name.strip():
                    raise ValueError("collection_name is required")
                collection_result = create_collection_with_items(conn, collection_name, selected_asset_ids)
                saved_collection_id = str(collection_result["collection"]["collection_id"])
            elif mode == "existing":
                if not collection_id:
                    raise ValueError("collection_id is required")
                collection_result = bulk_add_to_collection(conn, collection_id, selected_asset_ids)
                saved_collection_id = collection_id
            else:
                raise ValueError("unsupported collection save mode")
            failed = list(collection_result.get("failed") or [])
            status = "completed" if not failed else "partial" if collection_result.get("added_count", 0) else "failed"
            record_group_decision(
                conn,
                run_id=run_id,
                group_id=group_id,
                decision="save_collection",
                payload={"collection_id": saved_collection_id, "mode": mode},
            )
            batch = write_action_batch(
                conn,
                root_id=str(run["root_id"]),
                run_id=run_id,
                action="save_collection",
                status=status,
                request={"group_id": group_id, "mode": mode, "collection_id": collection_id, "asset_ids": asset_ids},
                result=collection_result,
            )
            conn.commit()
            return {
                "batch_id": batch["batch_id"],
                "run_id": run_id,
                "action": "save_collection",
                "status": status,
                "added_count": int(collection_result.get("added_count") or 0),
                "skipped_count": int(collection_result.get("skipped_count") or 0),
                "failed": failed,
                "result": collection_result,
            }

    def tag_group(
        self,
        run_id: str,
        group_id: str,
        *,
        mode: str,
        tags: list[str],
        asset_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            conn = self.require_conn()
            run = persisted_cluster_run(conn, run_id)
            selected_asset_ids = group_member_ids(conn, run_id, group_id, asset_ids)
            result = bulk_update_asset_tags(conn, selected_asset_ids, tags, mode=mode)
            failed = list(result.get("failed") or [])
            status = "completed" if not failed else "partial" if result.get("updated_count", 0) else "failed"
            decision = {"append": "tag_append", "replace": "tag_replace", "remove": "tag_remove"}.get(mode, "tag_append")
            record_group_decision(conn, run_id=run_id, group_id=group_id, decision=decision, payload={"tags": tags, "mode": mode})
            batch = write_action_batch(
                conn,
                root_id=str(run["root_id"]),
                run_id=run_id,
                action=f"tag:{mode}",
                status=status,
                request={"group_id": group_id, "mode": mode, "tags": tags, "asset_ids": asset_ids},
                result=result,
            )
            conn.commit()
            return {
                "batch_id": batch["batch_id"],
                "run_id": run_id,
                "action": f"tag:{mode}",
                "status": status,
                "updated_count": int(result.get("updated_count") or 0),
                "failed": failed,
                "result": result,
            }

    def refresh_run(self, run_id: str, *, mode: str = "incremental") -> dict[str, Any]:
        conn = self._read_conn()
        try:
            persisted_cluster_run(conn, run_id)
            return {
                "run_id": run_id,
                "mode": mode,
                "requires_full_rerun": True,
                "message": "第一版已保留 refresh API；请通过重新分析生成新 run，decision overlay 会继承整理状态。",
            }
        finally:
            conn.close()

    def mark_failed(self, job_id: str, error: Exception | str) -> None:
        with self._lock:
            conn = self.require_conn()
            # Failure recording owns recovery from any partial cluster write.
            try:
                conn.rollback()
            except Exception as rollback_error:
                if isinstance(error, BaseException):
                    error.add_note(f"Failed to discard partial image cluster work: {rollback_error!r}")
                    raise error from rollback_error
                raise
            with transaction(conn, mode="IMMEDIATE"):
                JobRepository(conn).mark_job_failed(job_id, error)

    def _active_root_job(self, conn: sqlite3.Connection, root_id: str) -> dict[str, Any] | None:
        return JobRuntimeService(conn).active_root_job(root_id, job_kind=IMAGE_CLUSTER_JOB_TYPE)

    def _fail_stale_image_cluster_jobs(self, conn: sqlite3.Connection) -> None:
        JobRepository(conn).fail_stale_active_jobs(
            job_type=IMAGE_CLUSTER_JOB_TYPE,
            stale_minutes=IMAGE_CLUSTER_STALE_MINUTES,
            error_message=IMAGE_CLUSTER_STALE_ERROR,
        )

    def _mark_running(self, conn: sqlite3.Connection, job_id: str, phase: str) -> bool:
        runtime = JobRuntimeService(conn)
        job = runtime.get_job(job_id)
        if job["job_kind"] != IMAGE_CLUSTER_JOB_TYPE:
            raise NotFoundError("聚类任务不存在")
        if job["status"] in {"queued", "paused"}:
            job = runtime.start_job(job_id, phase=phase, actor="image-cluster-worker")
        elif job["status"] == "running":
            job = runtime.heartbeat(job_id, phase=phase)
        elif job["status"] in {"cancelling", "cancelled"}:
            if job["status"] == "cancelling":
                runtime.finish_job(job_id, status="cancelled", phase="cancelled", actor="image-cluster-worker")
            conn.commit()
            return False
        else:
            raise ValueError(f"cannot start image cluster job from status {job['status']}")
        conn.commit()
        if job["status"] != "running":
            if self._cancelled(conn, job_id, phase):
                return False
            return runtime.get_job(job_id)["status"] == "running"
        return True

    def _cancelled(self, conn: sqlite3.Connection, job_id: str, phase: str) -> bool:
        if not JobManager(conn).should_stop_at_safe_boundary(job_id, phase=phase):
            return False
        runtime = JobRuntimeService(conn)
        job = runtime.get_job(job_id)
        if job["status"] not in TERMINAL_JOB_STATUSES:
            runtime.finish_job(job_id, status="cancelled", phase="cancelled", actor="image-cluster-worker")
            runtime.set_job_counts(
                job_id,
                total_items=int(job.get("total_items") or 0),
                processed_items=int(job.get("processed_items") or 0),
                success_items=int(job.get("success_items") or 0),
                failed_items=int(job.get("failed_items") or 0),
                skipped_items=int(job.get("skipped_items") or 0),
            )
        conn.commit()
        return True

    def _job_row(self, conn: sqlite3.Connection, job_id: str) -> dict[str, Any]:
        runtime = JobRuntimeService(conn)
        if not runtime.job_exists(job_id):
            raise NotFoundError("聚类任务不存在")
        row = runtime.get_job(job_id)
        if row["job_kind"] != IMAGE_CLUSTER_JOB_TYPE:
            raise NotFoundError("聚类任务不存在")
        return row

    def _result_response(
        self,
        conn: sqlite3.Connection,
        job: dict[str, Any],
        progress: dict[str, Any],
        result: dict[str, Any] | None,
    ) -> dict[str, Any]:
        return image_cluster_result_response(
            job,
            progress,
            result,
            load_assets=lambda asset_ids: self._asset_map(conn, asset_ids),
        )

    def _asset_map(self, conn: sqlite3.Connection, asset_ids: list[str]) -> dict[str, Any]:
        ids = [str(asset_id) for asset_id in asset_ids if str(asset_id)]
        if not ids:
            return {}
        unique_ids = list(dict.fromkeys(ids))
        rows: list[Any] = []
        for batch in iter_image_cluster_query_batches(unique_ids):
            placeholders = ",".join("?" for _item in batch)
            rows.extend(
                conn.execute(
                    f"""
                    SELECT a.*, r.display_name AS root_name
                    FROM assets a
                    JOIN library_roots r ON r.root_id=a.root_id
                    WHERE a.asset_id IN ({placeholders})
                    """,
                    batch,
                ).fetchall()
            )
        public_assets = getattr(self.asset_service, "public_assets", None)
        if callable(public_assets):
            serialized = public_assets(rows, conn=conn)
        else:
            # Keep lightweight injected test doubles compatible; production
            # AssetService always takes the batched branch above.
            serialized = [self.asset_service.public_asset(row, conn=conn) for row in rows]
        raw = {str(asset["asset_id"]): asset for asset in serialized}
        return {asset_id: raw[asset_id] for asset_id in ids if asset_id in raw}
