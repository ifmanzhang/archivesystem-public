from __future__ import annotations

import time
from typing import Callable

from backend.app.domains.jobs.job_lifecycle_policy import lifecycle_decision
from backend.app.domains.jobs.runtime import TERMINAL_JOB_STATUSES, JobRuntimeService
from backend.app.dtos.lifecycle import JobLifecycleDecision


def job_safe_boundary_decision(
    conn,
    job_id: str,
    *,
    phase: str | None = None,
    safe_boundary: str | None = "worker-loop",
    before_cancel: Callable[[], None] | None = None,
) -> JobLifecycleDecision:
    """Apply canonical pause/cancel commands at a durable worker checkpoint."""

    runtime = JobRuntimeService(conn)
    while True:
        row = conn.execute("SELECT job_kind, status FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        status = str(row["status"] if row else "cancelled")
        job_kind = str(row["job_kind"] if row else "unknown")
        if status in {"cancelling", "cancelled"}:
            if row and status == "cancelling":
                if before_cancel is not None:
                    before_cancel()
                runtime.record_event(
                    job_id,
                    "safe_boundary_cancel",
                    previous_status=status,
                    next_status="cancelled",
                    actor="worker",
                    safe_boundary=safe_boundary,
                    payload={"phase": phase or ""},
                )
                runtime.finish_job(
                    job_id,
                    status="cancelled",
                    phase="cancelled",
                    actor="worker",
                )
                conn.commit()
            return lifecycle_decision(
                job_kind=job_kind,
                job_id=job_id,
                action="safe_boundary_cancel",
                should_stop=True,
                previous_status=status,
                next_status="cancelled",
                safe_boundary=safe_boundary,
                diagnostic={"phase": phase or ""},
            )
        if status in {"pausing", "paused"}:
            if status == "pausing":
                runtime.mark_paused(job_id, actor="worker")
                conn.commit()
                continue
            time.sleep(0.5)
            continue
        if status in TERMINAL_JOB_STATUSES:
            return lifecycle_decision(
                job_kind=job_kind,
                job_id=job_id,
                action="safe_boundary_terminal",
                should_stop=True,
                previous_status=status,
                next_status=status,
                safe_boundary=safe_boundary,
                diagnostic={"phase": phase or ""},
            )
        return lifecycle_decision(
            job_kind=job_kind,
            job_id=job_id,
            action="safe_boundary_continue",
            should_stop=False,
            previous_status=status,
            next_status=status,
            safe_boundary=safe_boundary,
            diagnostic={"phase": phase or ""},
        )


def job_should_stop(conn, job_id: str, *, phase: str | None = None) -> bool:
    return bool(job_safe_boundary_decision(conn, job_id, phase=phase)["should_stop"])


__all__ = ["job_safe_boundary_decision", "job_should_stop"]
