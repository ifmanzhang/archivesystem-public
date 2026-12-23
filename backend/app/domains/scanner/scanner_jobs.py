from __future__ import annotations

import sqlite3
import time

from backend.app.domains.jobs.job_repository import JobRepository
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.domains.jobs.runtime.projections import runtime_job_to_run_result
from backend.app.domains.jobs.worker_control import job_safe_boundary_decision
from backend.app.dtos.job import JobRunResult
from backend.app.maintenance.coverage import mark_coverage_snapshots_stale


class WorkerJobCancelledBeforeStart(RuntimeError):
    def __init__(self, job_id: str):
        super().__init__(f"job {job_id} was cancelled before worker start")
        self.job_id = job_id


def wait_for_thumbnail_job_turn(conn, *, job_id: str, root_id: str, job_type: str) -> bool:
    if job_type != "thumbnail":
        return False
    repo = JobRepository(conn)
    runtime = JobRuntimeService(conn)
    last_wait_update = 0.0
    while True:
        if job_safe_boundary_decision(
            conn,
            job_id,
            phase="queued",
            safe_boundary="thumbnail:queue_wait",
        )["should_stop"]:
            _finish_cancelled_before_start(conn, job_id)
            return True
        try:
            if repo.has_stale_active_jobs(job_type="thumbnail", exclude_job_id=job_id):
                repo.fail_stale_active_jobs(job_type="thumbnail", exclude_job_id=job_id)
                conn.commit()
        except sqlite3.Error:
            try:
                conn.rollback()
            except sqlite3.Error:
                pass
        earlier = repo.earlier_active_job(root_id=root_id, job_type=job_type, job_id=job_id)
        if not earlier:
            return False
        now = time.monotonic()
        if now - last_wait_update >= 2.0:
            job = runtime.get_job(job_id)
            progress = {
                "waiting_on_job_id": earlier["job_id"],
                "phase": "queued",
            }
            if job.get("folder_path") is not None:
                progress["target_folder_path"] = str(job.get("folder_path") or "")
            runtime.heartbeat(job_id, phase="queued", progress=progress)
            conn.commit()
            last_wait_update = now
        time.sleep(0.5)


def start_or_resume_job(
    conn,
    *,
    job_id: str | None,
    root_id: str,
    job_type: str,
    phase: str,
) -> str:
    runtime = JobRuntimeService(conn)
    if job_id and runtime.job_exists(job_id):
        if wait_for_thumbnail_job_turn(conn, job_id=job_id, root_id=root_id, job_type=job_type):
            raise WorkerJobCancelledBeforeStart(job_id)
        if job_safe_boundary_decision(
            conn,
            job_id,
            phase=phase,
            safe_boundary=f"{job_type}:worker_start",
        )["should_stop"]:
            _finish_cancelled_before_start(conn, job_id)
            raise WorkerJobCancelledBeforeStart(job_id)
        job = runtime.get_job(job_id)
    else:
        job = runtime.create_job(
            job_id=job_id,
            job_kind=job_type,
            phase=phase,
            root_id=root_id,
            actor="scanner",
        )
        job_id = job["job_id"]
    status = str(job["status"])
    if status == "queued":
        job = runtime.start_job(job_id, phase=phase, actor="scanner")
    elif status == "paused":
        job = runtime.request_resume(job_id, actor="scanner")
    elif status == "running":
        job = runtime.heartbeat(job_id, phase=phase)
    if job["status"] != "running":
        if job_safe_boundary_decision(
            conn,
            job_id,
            phase=phase,
            safe_boundary=f"{job_type}:start_transition",
        )["should_stop"]:
            _finish_cancelled_before_start(conn, job_id)
            raise WorkerJobCancelledBeforeStart(job_id)
        job = runtime.get_job(job_id)
        if job["status"] != "running":
            raise ValueError(f"scanner worker did not acquire running job: {job['status']}")
    runtime.heartbeat(job_id, phase=phase)
    conn.commit()
    return job_id


def _finish_cancelled_before_start(conn, job_id: str) -> None:
    runtime = JobRuntimeService(conn)
    job = runtime.get_job(job_id)
    if job["status"] == "cancelling":
        runtime.finish_job(
            job_id,
            status="cancelled",
            phase="cancelled",
            error_message="Cancelled before worker started",
            actor="scanner",
        )
        conn.commit()


def mark_job_failed(conn, job_id: str, error: Exception | str) -> None:
    for attempt in range(6):
        try:
            try:
                conn.rollback()
            except sqlite3.Error:
                pass
            runtime = JobRuntimeService(conn)
            if runtime.job_exists(job_id):
                runtime.fail_job(job_id, error, actor="scanner")
            conn.commit()
            return
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() or attempt == 5:
                raise
            time.sleep(0.25 * (attempt + 1))


def finish_job(
    conn,
    job_id: str,
    stats,
    *,
    status: str,
    phase: str,
    error_message: str | None = None,
) -> None:
    runtime = JobRuntimeService(conn)
    job = runtime.get_job(job_id)
    progress = {
        "phase": phase,
        "total_items": int(stats.total_files or 0),
        "processed_items": int(stats.processed_files or 0),
        "created_assets": int(getattr(stats, "created_assets", 0) or 0),
        "updated_assets": int(getattr(stats, "updated_assets", 0) or 0),
        "failed_items": int(stats.failed_files or 0),
        "skipped_items": int(getattr(stats, "skipped_files", 0) or 0),
    }
    finished = runtime.finish_job(
        job_id,
        status=status,
        phase=phase,
        error_message=error_message,
        actor="scanner",
    )
    actual_status = str(finished["status"])
    if actual_status == status:
        runtime.set_job_counts(
            job_id,
            total_items=progress["total_items"],
            processed_items=progress["processed_items"],
            success_items=max(0, progress["processed_items"] - progress["failed_items"] - progress["skipped_items"]),
            failed_items=progress["failed_items"],
            skipped_items=progress["skipped_items"],
            progress=progress,
        )
    if job.get("root_id"):
        mark_coverage_snapshots_stale(
            conn,
            root_id=job["root_id"],
            reason=f"job:{job['job_kind']}:{actual_status}",
        )
    conn.commit()


def job_run_result(conn, job_id: str) -> JobRunResult:
    return runtime_job_to_run_result(JobRuntimeService(conn).get_job(job_id))


__all__ = [
    "finish_job",
    "job_run_result",
    "mark_job_failed",
    "start_or_resume_job",
    "wait_for_thumbnail_job_turn",
    "WorkerJobCancelledBeforeStart",
]
