from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from backend.app.domains.jobs.runtime.status import ACTIVE_JOB_STATUSES, TERMINAL_JOB_STATUSES


# Expired work behaves like cancellation and blocked work behaves like failure:
# both retain their diagnostic details for the longer failure window.
FAILED_CANCELLED_JOB_STATUSES = frozenset({"failed", "cancelled", "expired", "blocked"})
COMPLETED_JOB_STATUSES = frozenset({"completed", "completed_with_errors"})


@dataclass(frozen=True)
class JobHistoryRetentionPolicy:
    keep_recent_terminal_jobs: int = 30
    keep_recent_failed_cancelled_jobs: int = 50
    failed_cancelled_keep_days: int = 180
    completed_compact_after_days: int = 90
    prune_terminal_pending: bool = True

    @classmethod
    def from_legacy_args(
        cls,
        *,
        keep_recent_jobs: int = 30,
        prune_terminal_pending: bool = True,
    ) -> "JobHistoryRetentionPolicy":
        keep_recent = max(1, min(int(keep_recent_jobs), 500))
        return cls(
            keep_recent_terminal_jobs=keep_recent,
            keep_recent_failed_cancelled_jobs=max(50, keep_recent),
            prune_terminal_pending=prune_terminal_pending,
        )


def split_retained_and_compacted_job_ids(
    rows: list[Any],
    policy: JobHistoryRetentionPolicy,
    *,
    now: datetime | None = None,
) -> tuple[set[str], list[str]]:
    current_time = now or datetime.now()
    recent_terminal = {row["job_id"] for row in rows[: policy.keep_recent_terminal_jobs]}
    failed_cancelled_rows = [row for row in rows if row["status"] in FAILED_CANCELLED_JOB_STATUSES]
    recent_failed_cancelled = {
        row["job_id"]
        for row in failed_cancelled_rows[: policy.keep_recent_failed_cancelled_jobs]
    }
    retained: set[str] = set()
    compacted: list[str] = []
    for row in rows:
        job_id = row["job_id"]
        status = row["status"]
        if status in ACTIVE_JOB_STATUSES:
            retained.add(job_id)
            continue
        if job_id in recent_terminal or job_id in recent_failed_cancelled:
            retained.add(job_id)
            continue
        if status in FAILED_CANCELLED_JOB_STATUSES and _within_days(row, policy.failed_cancelled_keep_days, current_time):
            retained.add(job_id)
            continue
        if status in COMPLETED_JOB_STATUSES and not _older_than_days(row, policy.completed_compact_after_days, current_time):
            retained.add(job_id)
            continue
        compacted.append(job_id)
    return retained, compacted


def terminal_status_placeholders() -> str:
    return ",".join("?" for _ in TERMINAL_JOB_STATUSES)


def terminal_status_params() -> tuple[str, ...]:
    return tuple(sorted(TERMINAL_JOB_STATUSES))


def _within_days(row, days: int, now: datetime) -> bool:
    timestamp = _row_timestamp(row)
    if timestamp is None:
        return False
    return timestamp >= now - timedelta(days=max(0, days))


def _older_than_days(row, days: int, now: datetime) -> bool:
    timestamp = _row_timestamp(row)
    if timestamp is None:
        return True
    return timestamp < now - timedelta(days=max(0, days))


def _row_timestamp(row) -> datetime | None:
    value = row["finished_at"] or row["started_at"] or row["created_at"]
    if not value:
        return None
    text = str(value).replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        try:
            return datetime.strptime(text[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None


__all__ = [
    "ACTIVE_JOB_STATUSES",
    "FAILED_CANCELLED_JOB_STATUSES",
    "JobHistoryRetentionPolicy",
    "TERMINAL_JOB_STATUSES",
    "split_retained_and_compacted_job_ids",
    "terminal_status_params",
    "terminal_status_placeholders",
]
