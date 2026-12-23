from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class FailureClassification:
    error_code: str
    failure_category: str
    severity: str
    retryable: bool
    requires_user_action: bool
    recommended_action: str

    def as_update(self) -> dict[str, Any]:
        return {
            "error_code": self.error_code,
            "failure_category": self.failure_category,
            "severity": self.severity,
            "retryable": self.retryable,
            "requires_user_action": self.requires_user_action,
        }


_CATEGORY_DEFAULTS: dict[str, FailureClassification] = {
    "source_missing": FailureClassification("source_missing", "source_missing", "error", False, True, "fix_source"),
    "source_changed": FailureClassification("source_changed", "source_changed", "warning", False, True, "refresh_plan"),
    "destination_conflict": FailureClassification("destination_conflict", "destination_conflict", "warning", False, True, "fix_destination"),
    "permission_denied": FailureClassification("permission_denied", "permission_denied", "error", False, True, "fix_destination"),
    "read_error": FailureClassification("read_error", "read_error", "error", True, False, "retry"),
    "write_error": FailureClassification("write_error", "write_error", "error", True, False, "retry"),
    "checksum_mismatch": FailureClassification("checksum_mismatch", "checksum_mismatch", "critical", False, True, "inspect_report"),
    "dependency_missing": FailureClassification("dependency_missing", "dependency_missing", "error", False, True, "install_dependency"),
    "model_unavailable": FailureClassification("model_unavailable", "model_unavailable", "error", False, True, "install_dependency"),
    "vector_store_error": FailureClassification("vector_store_error", "vector_store_error", "error", False, True, "retry"),
    "database_transient": FailureClassification("database_transient", "database_transient", "warning", True, False, "retry"),
    "invalid_input": FailureClassification("invalid_input", "invalid_input", "error", False, True, "none"),
    "unsupported_media": FailureClassification("unsupported_media", "unsupported_media", "info", False, False, "ignore"),
    "cancelled_by_user": FailureClassification("cancelled_by_user", "cancelled_by_user", "info", True, False, "retry"),
    "stale_heartbeat": FailureClassification("stale_heartbeat", "stale_heartbeat", "warning", True, False, "retry"),
    "worker_interrupted": FailureClassification("worker_interrupted", "worker_interrupted", "warning", True, False, "retry"),
    "plan_expired": FailureClassification("plan_expired", "plan_expired", "warning", False, True, "refresh_plan"),
    "plan_changed": FailureClassification("plan_changed", "plan_changed", "warning", False, True, "refresh_plan"),
    "active_job_conflict": FailureClassification("active_job_conflict", "active_job_conflict", "warning", False, True, "none"),
    "readiness_blocked": FailureClassification("readiness_blocked", "readiness_blocked", "error", False, True, "inspect_report"),
    "internal_error": FailureClassification("internal_error", "internal_error", "error", True, False, "retry"),
}

_STATUS_TO_CATEGORY = {
    "read_error": "read_error",
    "write_error": "write_error",
    "hash_mismatch": "checksum_mismatch",
    "conflict": "destination_conflict",
    "source_changed": "source_changed",
    "skipped_link": "unsupported_media",
    "skipped_unsupported": "unsupported_media",
    "cancelled": "cancelled_by_user",
    "expired": "plan_expired",
    "blocked": "readiness_blocked",
}


def classify_failure(
    error: Exception | str | None = None,
    *,
    job_kind: str | None = None,
    status: str | None = None,
    error_code: str | None = None,
    context: dict[str, Any] | None = None,
) -> FailureClassification:
    del job_kind
    context = context or {}
    explicit = _normalize(error_code or context.get("error_code"))
    if explicit in _CATEGORY_DEFAULTS:
        return _CATEGORY_DEFAULTS[explicit]
    message = str(error or context.get("error_message") or "").strip().lower()
    message_category = _category_from_message(message)
    if message and message_category != "internal_error":
        return _CATEGORY_DEFAULTS[message_category]
    status_category = _STATUS_TO_CATEGORY.get(_normalize(status or context.get("status")))
    if status_category:
        return _CATEGORY_DEFAULTS[status_category]
    return _CATEGORY_DEFAULTS[message_category]


def _category_from_message(message: str) -> str:
    if not message:
        return "internal_error"
    if any(marker in message for marker in ("database is locked", "database locked", "busy", "another row available", "no more rows available")):
        return "database_transient"
    if any(marker in message for marker in ("stopped reporting progress", "stale", "heartbeat")):
        return "stale_heartbeat"
    if any(marker in message for marker in ("previous local service stopped", "worker interrupted", "service stopped")):
        return "worker_interrupted"
    if any(marker in message for marker in ("source file is missing", "source missing", "file not found", "no such file", "cannot find")):
        return "source_missing"
    if "source changed" in message:
        return "source_changed"
    if any(marker in message for marker in ("destination file already exists", "destination file appeared", "conflict")):
        return "destination_conflict"
    if any(marker in message for marker in ("permission denied", "access is denied", "unauthorized")):
        return "permission_denied"
    if any(marker in message for marker in ("read error", "failed to read")):
        return "read_error"
    if any(marker in message for marker in ("write error", "failed to write", "no space left", "disk full")):
        return "write_error"
    if any(marker in message for marker in ("7zip is not available", "ffmpeg", "exiftool", "dependency")):
        return "dependency_missing"
    if any(marker in message for marker in ("openclip", "model", "weights", "cache")):
        return "model_unavailable"
    if any(marker in message for marker in ("qdrant", "vector store", "collection")):
        return "vector_store_error"
    if "plan expired" in message:
        return "plan_expired"
    if any(marker in message for marker in ("plan changed", "plan hash mismatch", "regenerate plan")):
        return "plan_changed"
    if any(marker in message for marker in ("checksum mismatch", "hash mismatch", "final size changed")):
        return "checksum_mismatch"
    if "active jobs" in message or "active job" in message:
        return "active_job_conflict"
    if "readiness" in message or "blocked" in message:
        return "readiness_blocked"
    if "unsupported" in message:
        return "unsupported_media"
    if "invalid" in message:
        return "invalid_input"
    return "internal_error"


def _normalize(value: Any) -> str:
    return str(value or "").strip().lower().replace("-", "_").replace(" ", "_")


__all__ = ["FailureClassification", "classify_failure"]
