from __future__ import annotations

from typing import Any

from backend.app.domains.jobs.runtime.status import ACTIVE_JOB_STATUSES as CANONICAL_ACTIVE_JOB_STATUSES


ACTIVE_JOB_STATUSES = tuple(sorted(CANONICAL_ACTIVE_JOB_STATUSES))
# Compatibility export for callers that used the old two-store distinction.
RUNTIME_ACTIVE_JOB_STATUSES = ACTIVE_JOB_STATUSES


def ensure_no_active_jobs(conn, *, exclude_cleanup_plan_id: str | None = None) -> None:
    placeholders = ",".join("?" for _ in ACTIVE_JOB_STATUSES)
    job_row = conn.execute(
        f"SELECT COUNT(*) AS count FROM jobs WHERE status IN ({placeholders})",
        ACTIVE_JOB_STATUSES,
    ).fetchone()
    cleanup_params: list[Any] = []
    cleanup_exclude = ""
    if exclude_cleanup_plan_id:
        cleanup_exclude = " AND plan_id<>?"
        cleanup_params.append(exclude_cleanup_plan_id)
    cleanup_row = conn.execute(
        f"SELECT COUNT(*) AS count FROM cleanup_plans WHERE status IN ('pending', 'executing'){cleanup_exclude}",
        cleanup_params,
    ).fetchone()
    active_count = int(job_row["count"] or 0) + int(cleanup_row["count"] or 0)
    if active_count:
        raise ValueError("active jobs or cleanup plans exist; finish them before running diagnostics actions")
