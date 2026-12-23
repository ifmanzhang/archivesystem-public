from __future__ import annotations

import json
import sqlite3
import threading
from typing import Callable

from backend.app.core.errors import NotFoundError
from backend.app.domains.jobs.job_plan_recovery import recover_interrupted_plan_jobs
from backend.app.domains.jobs.job_repository import JobRepository
from backend.app.domains.jobs.job_stale_policies import stale_job_policy
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.domains.jobs.runtime.status import INTERACTIVE_JOB_KINDS
from backend.app.domains.jobs.runtime.projections import runtime_job_to_job_row
from backend.app.dtos.job import JobRow
from backend.app.infrastructure.sqlite.transactions import owned_read_connection, transaction


def recover_interrupted_jobs(conn: sqlite3.Connection) -> None:
    with transaction(conn, mode="IMMEDIATE"):
        recover_interrupted_plan_jobs(conn)
        JobRuntimeService(conn).recover_interrupted_jobs()


class JobService:
    """Application service for the canonical job runtime."""

    def __init__(
        self,
        *,
        lock: threading.RLock,
        require_conn: Callable[[], sqlite3.Connection],
        read_conn: Callable[[], sqlite3.Connection] | None = None,
    ):
        self._lock = lock
        self.require_conn = require_conn
        self._read_conn = read_conn

    def list_jobs(self, limit: int = 50) -> list[JobRow]:
        self._fail_stale_jobs_if_present()
        if self._read_conn is None:
            with self._lock:
                return _compatibility_job_rows(self.require_conn(), limit=limit)
        with owned_read_connection(self._read_conn) as conn:
            return _compatibility_job_rows(conn, limit=limit)

    def list_runtime_jobs(
        self,
        limit: int = 50,
        *,
        status: str | None = None,
        job_kind: str | None = None,
        root_id: str | None = None,
    ) -> list[dict]:
        with self._lock:
            return JobRuntimeService(self.require_conn()).list_jobs(
                limit=limit,
                status=status,
                job_kind=job_kind,
                root_id=root_id,
            )

    def create_runtime_job(
        self,
        *,
        job_kind: str,
        phase: str = "queued",
        root_id: str | None = None,
        asset_id: str | None = None,
        folder_path: str | None = None,
        scope: dict | None = None,
        options: dict | None = None,
        total_items: int = 0,
        items: list[dict] | None = None,
    ) -> dict:
        with self._lock:
            conn = self.require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                runtime = JobRuntimeService(conn)
                job = runtime.create_job(
                    job_kind=job_kind,
                    phase=phase,
                    root_id=root_id,
                    asset_id=asset_id,
                    folder_path=folder_path,
                    scope=scope,
                    options=options,
                    total_items=total_items,
                )
                if items:
                    for stage, stage_items in _group_runtime_items_by_stage(items).items():
                        runtime.add_items(job["job_id"], stage, stage_items)
                    job = runtime.get_job(job["job_id"])
                return job

    def get_runtime_job(self, job_id: str) -> dict:
        with self._lock:
            return JobRuntimeService(self.require_conn()).get_job(job_id)

    def list_runtime_items(self, job_id: str, *, status: str | None = None) -> list[dict]:
        with self._lock:
            return JobRuntimeService(self.require_conn()).list_items(job_id, status=status)

    def runtime_failure_summary(self, job_id: str) -> dict:
        with self._lock:
            return JobRuntimeService(self.require_conn()).failure_summary(job_id)

    def runtime_retry_plan_preview(
        self,
        job_id: str,
        *,
        mode: str = "retry_all_retryable",
        item_ids: list[str] | None = None,
    ) -> dict:
        with self._lock:
            return JobRuntimeService(self.require_conn()).retry_plan_preview(job_id, mode=mode, item_ids=item_ids)

    def retry_runtime_job(
        self,
        job_id: str,
        *,
        mode: str = "retry_all_retryable",
        item_ids: list[str] | None = None,
        policy: dict | None = None,
    ) -> dict:
        with self._lock:
            conn = self.require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                runtime = JobRuntimeService(conn)
                plan = runtime.plan_retry(job_id, mode=mode, item_ids=item_ids, policy=policy)
                return runtime.start_retry(plan["retry_plan_id"])

    def prepare_runtime_retry(
        self,
        job_id: str,
        *,
        mode: str = "retry_all_retryable",
        item_ids: list[str] | None = None,
        policy: dict | None = None,
    ) -> dict:
        with self._lock:
            conn = self.require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                runtime = JobRuntimeService(conn)
                source = runtime.get_job(job_id)
                plan = runtime.plan_retry(job_id, mode=mode, item_ids=item_ids, policy=policy)
                retry_policy = json.loads(plan["policy_json"] or "{}")
                retryable_item_ids = {str(item_id) for item_id in retry_policy.get("retryable_item_ids") or []}
                items = [
                    item
                    for item in runtime.list_items(job_id)
                    if item["item_id"] in retryable_item_ids and int(item.get("retryable") or 0)
                ]
                if not items:
                    raise ValueError("no retryable failed items")
                return {"source_job": source, "plan": plan, "retry_policy": retry_policy, "items": items}

    def mark_runtime_retry_executed(self, retry_plan_id: str, retry_job_id: str) -> None:
        with self._lock:
            conn = self.require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                JobRuntimeService(conn).mark_retry_plan_executed(retry_plan_id, retry_job_id)

    def configure_runtime_job(
        self,
        job_id: str,
        *,
        scope: dict | None = None,
        options: dict | None = None,
        retry_of_job_id: str | None = None,
        attempt_index: int | None = None,
        retry_policy: dict | None = None,
        progress: dict | None = None,
    ) -> dict:
        with self._lock:
            conn = self.require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                return JobRuntimeService(conn).configure_job(
                    job_id,
                    scope=scope,
                    options=options,
                    retry_of_job_id=retry_of_job_id,
                    attempt_index=attempt_index,
                    retry_policy=retry_policy,
                    progress=progress,
                    actor="job-service",
                )

    def ignore_runtime_items(self, job_id: str, item_ids: list[str]) -> dict:
        return self._mark_runtime_items(job_id, item_ids, action="ignore")

    def resolve_runtime_items(self, job_id: str, item_ids: list[str]) -> dict:
        return self._mark_runtime_items(job_id, item_ids, action="resolve")

    def _mark_runtime_items(self, job_id: str, item_ids: list[str], *, action: str) -> dict:
        with self._lock:
            conn = self.require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                scoped_item_ids = _runtime_item_ids_for_job(conn, job_id, item_ids)
                runtime = JobRuntimeService(conn)
                count = runtime.ignore_items(scoped_item_ids) if action == "ignore" else runtime.resolve_items(scoped_item_ids)
                return {"updated_items": count}

    def _fail_stale_jobs_if_present(self) -> None:
        with self._lock:
            conn = self.require_conn()
            try:
                with transaction(conn, mode="IMMEDIATE"):
                    runtime = JobRuntimeService(conn)
                    for job_type in ("scan", "metadata", "thumbnail", "embedding", "video", "image_cluster"):
                        policy = stale_job_policy(job_type)
                        runtime.fail_stale_jobs(
                            job_kind=job_type,
                            stale_minutes=policy.stale_minutes,
                            error_message=policy.error_message,
                        )
            except sqlite3.Error:
                pass

    def find_active_processing_job(
        self,
        root_id: str,
        *,
        job_type: str,
        target_folder_path: str = "",
    ) -> dict | None:
        with self._lock:
            conn = self.require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                repo = JobRepository(conn)
                repo.expire_stale_created_jobs(root_id)
                repo.fail_stale_active_jobs(job_type=job_type)
                return repo.active_job_for_target(
                    root_id=root_id,
                    job_type=job_type,
                    target_folder_path=target_folder_path,
                )

    def create_or_reuse_processing_job(
        self,
        root_id: str,
        *,
        job_type: str,
        phase: str = "planning",
        target_folder_path: str | None = None,
        scope: dict | None = None,
        options: dict | None = None,
        retry_of_job_id: str | None = None,
        attempt_index: int = 1,
        retry_policy: dict | None = None,
    ) -> tuple[dict, bool]:
        with self._lock:
            conn = self.require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                repo = JobRepository(conn)
                if not repo.root_exists_for_jobs(root_id):
                    raise NotFoundError("root not found")
                repo.expire_stale_created_jobs(root_id)
                repo.fail_stale_active_jobs(job_type=job_type)
                existing = repo.active_job_for_target(
                    root_id=root_id,
                    job_type=job_type,
                    target_folder_path=target_folder_path or "",
                )
                if existing:
                    return existing, False
                return (
                    repo.create_scan_job(
                        root_id=root_id,
                        job_type=job_type,
                        phase=phase,
                        scope=scope,
                        options=options,
                        retry_of_job_id=retry_of_job_id,
                        attempt_index=attempt_index,
                        retry_policy=retry_policy,
                        progress=(
                            {"target_folder_path": target_folder_path or ""}
                            if target_folder_path is not None
                            else None
                        ),
                    ),
                    True,
                )

    def create_processing_job(
        self,
        root_id: str,
        *,
        job_type: str,
        phase: str = "planning",
        target_folder_path: str | None = None,
        scope: dict | None = None,
        options: dict | None = None,
        retry_of_job_id: str | None = None,
        attempt_index: int = 1,
        retry_policy: dict | None = None,
    ) -> dict:
        with self._lock:
            conn = self.require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                repo = JobRepository(conn)
                if not repo.root_exists_for_jobs(root_id):
                    raise NotFoundError("root not found")
                return repo.create_scan_job(
                    root_id=root_id,
                    job_type=job_type,
                    phase=phase,
                    scope=scope,
                    options=options,
                    retry_of_job_id=retry_of_job_id,
                    attempt_index=attempt_index,
                    retry_policy=retry_policy,
                    progress=(
                        {"target_folder_path": target_folder_path or ""}
                        if target_folder_path is not None
                        else None
                    ),
                )

    def create_video_job(
        self,
        *,
        root_id: str | None = None,
        asset_id: str | None = None,
        phase: str = "video_metadata",
        scope: dict | None = None,
        options: dict | None = None,
        retry_of_job_id: str | None = None,
        attempt_index: int = 1,
        retry_policy: dict | None = None,
    ) -> dict:
        with self._lock:
            conn = self.require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                repo = JobRepository(conn)
                target_root_id = root_id
                if asset_id:
                    target_root_id = repo.video_asset_root_id(asset_id)
                    if not target_root_id:
                        raise NotFoundError("video asset not found")
                if not target_root_id:
                    raise ValueError("root_id or asset_id is required")
                if not repo.root_exists_for_jobs(target_root_id):
                    raise NotFoundError("root not found")
                return repo.create_scan_job(
                    root_id=target_root_id,
                    job_type="video",
                    phase=phase,
                    asset_id=asset_id,
                    scope=scope,
                    options=options,
                    retry_of_job_id=retry_of_job_id,
                    attempt_index=attempt_index,
                    retry_policy=retry_policy,
                )

    def ensure_no_active_root_jobs(self, root_id: str | None, *, exclude_job_id: str | None = None) -> None:
        if not root_id:
            return
        with self._lock:
            conn = self.require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                repo = JobRepository(conn)
                repo.expire_stale_created_jobs(root_id, exclude_job_id)
                if JobRuntimeService(conn).active_root_job(root_id, exclude_job_id=exclude_job_id):
                    raise ValueError("root has an active scan/index/thumbnail job")
                if repo.active_cleanup_plan(root_id):
                    raise ValueError("root has an active cleanup job")

    def mark_failed(self, job_id: str, error: Exception | str) -> None:
        with self._lock:
            conn = self.require_conn()
            try:
                conn.rollback()
            except Exception as rollback_error:
                if isinstance(error, BaseException):
                    error.add_note(f"Failed to discard partial job work: {rollback_error!r}")
                    raise error from rollback_error
                raise
            with transaction(conn, mode="IMMEDIATE"):
                runtime = JobRuntimeService(conn)
                if runtime.job_exists(job_id):
                    runtime.fail_job(job_id, error, actor="job-service")

    def cancel_job(self, job_id: str) -> dict:
        return self._control(job_id, "cancel")

    def pause_job(self, job_id: str) -> dict:
        return self._control(job_id, "pause")

    def resume_job(self, job_id: str) -> dict:
        return self._control(job_id, "resume")

    def _control(self, job_id: str, action: str) -> dict:
        with self._lock:
            conn = self.require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                runtime = JobRuntimeService(conn)
                job = runtime.get_job(job_id)
                if job["job_kind"] not in INTERACTIVE_JOB_KINDS:
                    raise ValueError(f"interactive control is not supported for job kind {job['job_kind']}")
                if action == "cancel":
                    return runtime.request_cancel(job_id)
                if action == "pause":
                    return runtime.request_pause(job_id)
                return runtime.request_resume(job_id)


def _group_runtime_items_by_stage(items: list[dict]) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for item in items:
        stage = str(item.get("stage") or "default")
        grouped.setdefault(stage, []).append({key: value for key, value in item.items() if key != "stage"})
    return grouped


def _runtime_item_ids_for_job(conn: sqlite3.Connection, job_id: str, item_ids: list[str]) -> list[str]:
    runtime = JobRuntimeService(conn)
    runtime.get_job(job_id)
    scoped_ids = list(dict.fromkeys(str(item_id or "").strip() for item_id in item_ids if str(item_id or "").strip()))
    if not scoped_ids:
        return []
    placeholders = ",".join("?" for _ in scoped_ids)
    rows = conn.execute(
        f"SELECT item_id FROM job_items WHERE job_id=? AND item_id IN ({placeholders})",
        [job_id, *scoped_ids],
    ).fetchall()
    found = {row["item_id"] for row in rows}
    if any(item_id not in found for item_id in scoped_ids):
        raise NotFoundError("job item not found for job")
    return scoped_ids


def _compatibility_job_rows(conn: sqlite3.Connection, *, limit: int) -> list[JobRow]:
    jobs = JobRuntimeService(conn).list_jobs(limit=min(max(int(limit or 50), 1), 500) * 2)
    return [runtime_job_to_job_row(job) for job in jobs if job.get("job_kind") != "copy_verify"][:limit]


__all__ = ["JobService", "recover_interrupted_jobs"]
