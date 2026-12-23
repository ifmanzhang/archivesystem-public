from __future__ import annotations

from typing import Any


def build_retry_plan_preview(
    *,
    source_job_id: str,
    items: list[dict[str, Any]],
    mode: str = "retry_all_retryable",
) -> dict[str, Any]:
    retryable_items = [item for item in items if _is_retryable(item)]
    ignored_items = [item for item in items if str(item.get("status") or "") in {"ignored", "resolved"}]
    retryable_ids = {str(item["item_id"]) for item in retryable_items}
    ignored_ids = {str(item["item_id"]) for item in ignored_items}
    blocked_items = [
        item
        for item in items
        if str(item.get("item_id") or "") not in retryable_ids
        and str(item.get("item_id") or "") not in ignored_ids
    ]
    return {
        "source_job_id": source_job_id,
        "status": "preview",
        "mode": mode,
        "total_items": len(items),
        "retryable_items": len(retryable_items),
        "blocked_items": len(blocked_items),
        "ignored_items": len(ignored_items),
        "retryable_item_ids": [str(item["item_id"]) for item in retryable_items],
        "blocked_item_ids": [str(item["item_id"]) for item in blocked_items],
        "ignored_item_ids": [str(item["item_id"]) for item in ignored_items],
    }


def retry_policy_payload(items: list[dict[str, Any]], *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    preview = build_retry_plan_preview(source_job_id="", items=items)
    return {
        **(extra or {}),
        "item_ids": [str(item["item_id"]) for item in items],
        "retryable_item_ids": preview["retryable_item_ids"],
    }


def _is_retryable(item: dict[str, Any]) -> bool:
    status = str(item.get("status") or "")
    return bool(item.get("retryable")) and status not in {"ignored", "resolved"}


__all__ = ["build_retry_plan_preview", "retry_policy_payload"]
