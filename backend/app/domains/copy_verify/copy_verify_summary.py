from __future__ import annotations

from typing import Iterable

from backend.app.domains.copy_verify.copy_verify_types import CopySourceItem, CopySummary

ITEM_RETRY_STATUSES = {"pending", "read_error", "write_error", "cancelled"}
ITEM_ERROR_STATUSES = {
    "conflict",
    "source_changed",
    "hash_mismatch",
    "read_error",
    "write_error",
    "cancelled",
    "skipped_link",
    "skipped_unsupported",
}
ITEM_SKIPPED_STATUSES = {"conflict", "skipped_link", "skipped_unsupported"}
ITEM_CRITICAL_STATUSES = {"hash_mismatch"}



def summarize_items(items: Iterable[CopySourceItem]) -> CopySummary:
    summary = {
        "processed_files": 0,
        "verified_files": 0,
        "conflict_files": 0,
        "skipped_files": 0,
        "failed_files": 0,
        "critical_failures": 0,
        "copied_bytes": 0,
    }
    for item in items:
        status = item["status"]
        if status != "pending":
            summary["processed_files"] += 1
        if status == "verified":
            summary["verified_files"] += 1
        if status == "conflict":
            summary["conflict_files"] += 1
        if status in ITEM_SKIPPED_STATUSES:
            summary["skipped_files"] += 1
        if status in ITEM_ERROR_STATUSES and status not in ITEM_SKIPPED_STATUSES:
            summary["failed_files"] += 1
        if status in ITEM_CRITICAL_STATUSES:
            summary["critical_failures"] += 1
        summary["copied_bytes"] += int(item.get("bytes_copied") or 0)
    return summary



