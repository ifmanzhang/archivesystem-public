from __future__ import annotations

from typing import Any


ACTIVE_JOB_STATUSES = frozenset({"queued", "running", "pausing", "paused", "cancelling"})
TERMINAL_JOB_STATUSES = frozenset({"completed", "completed_with_errors", "failed", "cancelled", "expired", "blocked"})
ACTIVE_ITEM_STATUSES = frozenset({"pending", "running"})
TERMINAL_ITEM_STATUSES = frozenset({"succeeded", "failed", "skipped", "cancelled", "ignored", "resolved"})

PROCESSING_JOB_KINDS = frozenset({"scan", "metadata", "thumbnail", "embedding", "video", "image_cluster"})
COPY_JOB_KINDS = frozenset({"copy_verify"})
PLAN_JOB_KINDS = frozenset({"import_preflight", "storage_cleanup", "archive_package", "diagnostics_action"})
INTERACTIVE_JOB_KINDS = PROCESSING_JOB_KINDS | COPY_JOB_KINDS

SETTLED_ITEM_STATUS_BY_JOB_STATUS = {
    "completed": "succeeded",
    "completed_with_errors": "failed",
    "failed": "failed",
    "cancelled": "cancelled",
    "expired": "cancelled",
    "blocked": "failed",
}

_CANONICAL_ITEM_STATUS_BY_COMPATIBILITY_STATUS = {
    "copying": "running",
    "verifying": "running",
    "done": "succeeded",
}


def canonical_item_status(value: Any) -> str:
    status = str(value or "pending")
    canonical = _CANONICAL_ITEM_STATUS_BY_COMPATIBILITY_STATUS.get(status, status)
    if canonical not in ACTIVE_ITEM_STATUSES | TERMINAL_ITEM_STATUSES:
        return "failed" if canonical.endswith("error") else canonical
    return canonical


def compatibility_job_status(value: Any) -> str:
    status = str(value or "")
    return "created" if status == "queued" else status


def compatibility_item_status(value: Any) -> str:
    status = str(value or "")
    return "done" if status == "succeeded" else status


__all__ = [
    "ACTIVE_ITEM_STATUSES",
    "ACTIVE_JOB_STATUSES",
    "COPY_JOB_KINDS",
    "INTERACTIVE_JOB_KINDS",
    "PLAN_JOB_KINDS",
    "PROCESSING_JOB_KINDS",
    "SETTLED_ITEM_STATUS_BY_JOB_STATUS",
    "TERMINAL_ITEM_STATUSES",
    "TERMINAL_JOB_STATUSES",
    "canonical_item_status",
    "compatibility_item_status",
    "compatibility_job_status",
]
