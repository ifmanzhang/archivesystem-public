from __future__ import annotations

import sqlite3
from typing import Any

from backend.app.domains.jobs.runtime import ACTIVE_JOB_STATUSES, JobRuntimeService
from backend.app.infrastructure.sqlite.transactions import transaction


class JobRepository:
    """Canonical persistence gateway for processing jobs.

    The historical class name is retained for callers while all lifecycle
    state now lives in ``jobs``/``job_items``.
    """

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def root_exists_for_jobs(self, root_id: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM library_roots WHERE root_id=? AND status IN ('active', 'offline')",
            (root_id,),
        ).fetchone()
        return bool(row)

    def video_asset_root_id(self, asset_id: str) -> str | None:
        row = self.conn.execute(
            "SELECT root_id FROM assets WHERE asset_id=? AND media_type='video'",
            (asset_id,),
        ).fetchone()
        return row["root_id"] if row else None

    def create_scan_job(
        self,
        *,
        root_id: str,
        job_type: str,
        phase: str,
        asset_id: str | None = None,
        scope: dict[str, Any] | None = None,
        options: dict[str, Any] | None = None,
        retry_of_job_id: str | None = None,
        attempt_index: int = 1,
        retry_policy: dict[str, Any] | None = None,
        progress: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        target_folder_path = str((progress or {}).get("target_folder_path") or "") or None
        return JobRuntimeService(self.conn).create_job(
            job_kind=job_type,
            phase=phase,
            root_id=root_id,
            asset_id=asset_id,
            folder_path=target_folder_path,
            scope=scope,
            options=options,
            retry_of_job_id=retry_of_job_id,
            attempt_index=attempt_index,
            retry_policy=retry_policy,
            progress=progress,
            actor="job-repository",
        )

    def active_job_for_target(self, *, root_id: str, job_type: str, target_folder_path: str) -> dict[str, Any] | None:
        placeholders = ",".join("?" for _ in ACTIVE_JOB_STATUSES)
        row = self.conn.execute(
            f"""
            SELECT *
            FROM jobs
            WHERE root_id=?
              AND job_kind=?
              AND status IN ({placeholders})
              AND COALESCE(folder_path, '')=?
            ORDER BY datetime(COALESCE(queued_at, started_at, created_at)), job_id
            LIMIT 1
            """,
            (root_id, job_type, *sorted(ACTIVE_JOB_STATUSES), target_folder_path or ""),
        ).fetchone()
        return dict(row) if row else None

    def expire_stale_created_jobs(self, root_id: str, exclude_job_id: str | None = None) -> None:
        rows = self.conn.execute(
            """
            SELECT job_id
            FROM jobs
            WHERE root_id=?
              AND status='queued'
              AND job_id<>COALESCE(?, '')
              AND datetime(COALESCE(last_heartbeat_at, queued_at, created_at)) < datetime('now', '-60 seconds')
            """,
            (root_id, exclude_job_id),
        ).fetchall()
        runtime = JobRuntimeService(self.conn)
        for row in rows:
            runtime.finish_job(
                row["job_id"],
                status="cancelled",
                phase="cancelled",
                error_message="queued job expired before worker started",
                actor="queued-expiry",
            )

    def has_stale_active_jobs(
        self,
        *,
        job_type: str,
        stale_minutes: int = 30,
        exclude_job_id: str | None = None,
    ) -> bool:
        row = self.conn.execute(
            """
            SELECT 1
            FROM jobs
            WHERE job_kind=?
              AND status IN ('queued', 'running', 'pausing', 'cancelling')
              AND job_id<>COALESCE(?, '')
              AND datetime(COALESCE(last_heartbeat_at, started_at, queued_at, created_at)) < datetime('now', ?)
            LIMIT 1
            """,
            (job_type, exclude_job_id, f"-{max(1, int(stale_minutes))} minutes"),
        ).fetchone()
        return bool(row)

    def fail_stale_active_jobs(
        self,
        *,
        job_type: str = "thumbnail",
        stale_minutes: int = 30,
        exclude_job_id: str | None = None,
        error_message: str | None = None,
    ) -> None:
        stale_error = error_message or f"{job_type} job stopped reporting progress; marked failed so a new job can run"
        with transaction(self.conn, mode="IMMEDIATE"):
            rows = self.conn.execute(
                """
                SELECT job_id
                FROM jobs
                WHERE job_kind=?
                  AND status IN ('queued', 'running', 'pausing', 'cancelling')
                  AND job_id<>COALESCE(?, '')
                  AND datetime(COALESCE(last_heartbeat_at, started_at, queued_at, created_at)) < datetime('now', ?)
                """,
                (job_type, exclude_job_id, f"-{max(1, int(stale_minutes))} minutes"),
            ).fetchall()
            runtime = JobRuntimeService(self.conn)
            for row in rows:
                runtime.fail_job(row["job_id"], stale_error, actor="stale-check", error_code="stale_heartbeat")

    def mark_job_failed(self, job_id: str, error: Exception | str) -> None:
        runtime = JobRuntimeService(self.conn)
        if runtime.job_exists(job_id):
            runtime.fail_job(job_id, error, actor="job-repository")

    def earlier_active_job(self, *, root_id: str, job_type: str, job_id: str):
        return self.conn.execute(
            """
            SELECT other.job_id, other.status
            FROM jobs AS current
            JOIN jobs AS other
              ON other.root_id=current.root_id
             AND other.job_kind=current.job_kind
             AND other.job_id<>current.job_id
            WHERE current.job_id=?
              AND current.root_id=?
              AND current.job_kind=?
              AND other.status IN ('queued', 'running', 'pausing', 'cancelling')
              AND (
                datetime(COALESCE(other.queued_at, other.started_at, other.created_at))
                  < datetime(COALESCE(current.queued_at, current.started_at, current.created_at))
                OR (
                  datetime(COALESCE(other.queued_at, other.started_at, other.created_at))
                    = datetime(COALESCE(current.queued_at, current.started_at, current.created_at))
                  AND other.job_id < current.job_id
                )
              )
            ORDER BY datetime(COALESCE(other.queued_at, other.started_at, other.created_at)), other.job_id
            LIMIT 1
            """,
            (job_id, root_id, job_type),
        ).fetchone()

    def active_root_job(self, root_id: str, exclude_job_id: str | None = None):
        params: list[Any] = [root_id]
        exclude_clause = ""
        if exclude_job_id:
            exclude_clause = "AND job_id<>?"
            params.append(exclude_job_id)
        return self.conn.execute(
            f"""
            SELECT job_id
            FROM jobs
            WHERE root_id=?
              AND status IN ('queued', 'running', 'pausing', 'paused', 'cancelling')
              AND job_kind<>'copy_verify'
              {exclude_clause}
            LIMIT 1
            """,
            params,
        ).fetchone()

    def active_cleanup_plan(self, root_id: str):
        return self.conn.execute(
            """
            SELECT plan_id
            FROM cleanup_plans
            WHERE root_id=? AND status='executing'
            LIMIT 1
            """,
            (root_id,),
        ).fetchone()


__all__ = ["JobRepository"]
