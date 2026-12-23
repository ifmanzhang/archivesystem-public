from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.app.domains.copy_verify.copy_verify import public_algorithm_name, write_json_report
from backend.app.domains.copy_verify.copy_verify_summary import summarize_items
from backend.app.domains.jobs.failure_classifier import classify_failure


COPY_JOB_KIND = "copy_verify"
COPY_STAGE = "copy"
COPY_SKIPPED_STATUSES = {"skipped_link", "skipped_unsupported"}
COPY_FAILED_STATUSES = {"conflict", "source_changed", "hash_mismatch", "read_error", "write_error"}

_ERROR_CODE_TO_COPY_STATUS = {
    "destination_conflict": "conflict",
    "source_changed": "source_changed",
    "checksum_mismatch": "hash_mismatch",
    "read_error": "read_error",
    "write_error": "write_error",
    "cancelled_by_user": "cancelled",
    "unsupported_media": "skipped_unsupported",
}


def runtime_item_from_copy_source(item: dict[str, Any]) -> dict[str, Any]:
    copy_status = str(item.get("status") or "pending")
    source = _copy_source_payload(item)
    diagnostic = _copy_diagnostic_payload(item, copy_status=copy_status)
    runtime_status = "pending"
    classification = None
    if copy_status in COPY_SKIPPED_STATUSES:
        runtime_status = "skipped"
        classification = classify_failure(status=copy_status, context={"error_message": item.get("error_message")})
    payload = {
        "stage": COPY_STAGE,
        "relative_path": item["relative_path"],
        "status": runtime_status,
        "source": source,
        "total_units": 1,
        "processed_units": 1 if runtime_status == "skipped" else 0,
        "bytes_total": int(item.get("size_bytes") or 0),
        "bytes_processed": int(item.get("bytes_copied") or 0),
        "diagnostic": diagnostic,
    }
    if classification is not None:
        payload.update(
            {
                "error_code": classification.error_code,
                "error_message": item.get("error_message"),
                "failure_category": classification.failure_category,
                "severity": classification.severity,
                "retryable": classification.retryable,
                "requires_user_action": classification.requires_user_action,
            }
        )
    return payload


def runtime_item_from_retry_source(item: dict[str, Any], *, attempt_index: int) -> dict[str, Any]:
    source = _load_json_dict(item.get("source_json"))
    diagnostic = _load_json_dict(item.get("diagnostic_json"))
    diagnostic["copy_status"] = "pending"
    return {
        "stage": COPY_STAGE,
        "relative_path": item["relative_path"],
        "status": "pending",
        "source": source,
        "attempt_index": attempt_index,
        "total_units": 1,
        "processed_units": 0,
        "bytes_total": int(item.get("bytes_total") or source.get("size_bytes") or 0),
        "bytes_processed": 0,
        "diagnostic": diagnostic,
    }


def runtime_update_from_copy_result(result: dict[str, Any]) -> dict[str, Any]:
    copy_status = str(result.get("status") or "write_error")
    diagnostic = _copy_diagnostic_payload(result, copy_status=copy_status)
    payload: dict[str, Any] = {
        "processed_units": 1,
        "bytes_processed": int(result.get("bytes_copied") or 0),
        "diagnostic": diagnostic,
    }
    if copy_status == "verified":
        return {
            **payload,
            "status": "succeeded",
            "error_code": None,
            "error_message": None,
            "failure_category": None,
            "severity": None,
            "retryable": False,
            "requires_user_action": False,
        }
    if copy_status in COPY_SKIPPED_STATUSES:
        classification = classify_failure(status=copy_status, context={"error_message": result.get("error_message")})
        return {
            **payload,
            "status": "skipped",
            "error_code": classification.error_code,
            "error_message": result.get("error_message"),
            "failure_category": classification.failure_category,
            "severity": classification.severity,
            "retryable": classification.retryable,
            "requires_user_action": classification.requires_user_action,
        }
    if copy_status == "cancelled":
        classification = classify_failure(status=copy_status, context={"error_message": result.get("error_message")})
        return {
            **payload,
            "status": "cancelled",
            "error_code": classification.error_code,
            "error_message": result.get("error_message"),
            "failure_category": classification.failure_category,
            "severity": classification.severity,
            "retryable": classification.retryable,
            "requires_user_action": classification.requires_user_action,
        }
    classification = classify_failure(status=copy_status, context={"error_message": result.get("error_message")})
    return {
        **payload,
        "status": "failed",
        "error_code": classification.error_code,
        "error_message": result.get("error_message"),
        "failure_category": classification.failure_category,
        "severity": classification.severity,
        "retryable": classification.retryable,
        "requires_user_action": classification.requires_user_action,
    }


def public_copy_job_from_runtime(job: dict[str, Any], items: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    scope = _load_json_dict(job.get("scope_json"))
    options = _load_json_dict(job.get("options_json"))
    source_roots = _root_list(scope.get("source_roots"))
    destination_roots = _root_list(scope.get("destination_roots"))
    public_items = [public_copy_item_from_runtime(item) for item in (items or [])]
    summary = summarize_items(public_items)
    total_bytes = int(options.get("total_bytes") or sum(int(item.get("size_bytes") or 0) for item in public_items))
    report_path = job.get("report_path") or options.get("report_path")
    return {
        "job_id": job["job_id"],
        "status": _public_copy_job_status(str(job["status"])),
        "source_root_path": source_roots[0]["path"] if source_roots else None,
        "source_root_label": source_roots[0]["label"] if source_roots else "",
        "source_roots": source_roots,
        "destination_root_path": destination_roots[0]["path"] if destination_roots else None,
        "destination_root_label": destination_roots[0]["label"] if destination_roots else "",
        "destination_roots": destination_roots,
        "algorithm": public_algorithm_name(str(options.get("algorithm") or "xxhash64")),
        "copy_concurrency": int(options.get("copy_concurrency") or 1),
        "verify_concurrency": int(options.get("verify_concurrency") or 1),
        "total_files": int(job.get("total_items") or len(public_items)),
        "total_bytes": total_bytes,
        "processed_files": summary["processed_files"],
        "verified_files": summary["verified_files"],
        "conflict_files": summary["conflict_files"],
        "skipped_files": summary["skipped_files"],
        "failed_files": summary["failed_files"],
        "critical_failures": summary["critical_failures"],
        "copied_bytes": summary["copied_bytes"],
        "error_message": job.get("error_message"),
        "report_name": Path(report_path).name if report_path else None,
        "created_at": job.get("created_at"),
        "started_at": job.get("started_at"),
        "finished_at": job.get("finished_at"),
    }


def public_copy_item_from_runtime(item: dict[str, Any]) -> dict[str, Any]:
    source = _load_json_dict(item.get("source_json"))
    diagnostic = _load_json_dict(item.get("diagnostic_json"))
    relative_path = str(item.get("relative_path") or source.get("relative_path") or "")
    return {
        "item_id": item["item_id"],
        "job_id": item["job_id"],
        "relative_path": relative_path,
        "source_root_path": source.get("source_root_path"),
        "source_root_label": source.get("source_root_label"),
        "source_relative_path": source.get("source_relative_path") or relative_path,
        "file_name": source.get("file_name") or Path(relative_path).name,
        "size_bytes": int(item.get("bytes_total") or source.get("size_bytes") or 0),
        "source_hash": diagnostic.get("source_hash"),
        "destination_hash": diagnostic.get("destination_hash"),
        "status": _public_copy_item_status(item, diagnostic),
        "error_message": item.get("error_message"),
        "bytes_copied": int(item.get("bytes_processed") or diagnostic.get("bytes_copied") or 0),
        "started_at": item.get("started_at"),
        "finished_at": item.get("finished_at"),
    }


def write_runtime_copy_report(path: Path, job: dict[str, Any], items: list[dict[str, Any]]) -> None:
    public_items = [public_copy_item_from_runtime(item) for item in items]
    payload = {
        "format": "ArchiveSystem Copy Verify Report",
        "version": 2,
        "job": public_copy_job_from_runtime(job, items),
        "critical_failures": [item for item in public_items if item["status"] == "hash_mismatch"],
        "items": public_items,
    }
    write_json_report(path, payload)


def copy_terminal_status_from_items(items: list[dict[str, Any]]) -> str:
    public_items = [public_copy_item_from_runtime(item) for item in items]
    summary = summarize_items(public_items)
    if summary["failed_files"] or summary["conflict_files"] or summary["skipped_files"] or summary["critical_failures"]:
        return "completed_with_errors"
    return "completed"


def _copy_source_payload(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "relative_path": item["relative_path"],
        "source_root_path": item.get("source_root_path"),
        "source_root_label": item.get("source_root_label"),
        "source_relative_path": item.get("source_relative_path") or item["relative_path"],
        "file_name": item.get("file_name") or Path(str(item["relative_path"])).name,
        "size_bytes": int(item.get("size_bytes") or 0),
        "mtime_ns": int(item.get("mtime_ns") or 0),
    }


def _copy_diagnostic_payload(item: dict[str, Any], *, copy_status: str) -> dict[str, Any]:
    diagnostic = dict(item.get("diagnostic") or {})
    diagnostic.update(
        {
            "copy_status": copy_status,
            "source_hash": item.get("source_hash"),
            "destination_hash": item.get("destination_hash"),
            "bytes_copied": int(item.get("bytes_copied") or 0),
        }
    )
    return {key: value for key, value in diagnostic.items() if value is not None}


def _public_copy_job_status(status: str) -> str:
    if status == "queued":
        return "created"
    return status


def _public_copy_item_status(item: dict[str, Any], diagnostic: dict[str, Any]) -> str:
    copy_status = diagnostic.get("copy_status")
    if copy_status:
        return str(copy_status)
    status = str(item.get("status") or "")
    if status == "pending":
        return "pending"
    if status == "running":
        return "copying"
    if status == "succeeded":
        return "verified"
    if status == "cancelled":
        return "cancelled"
    if status == "skipped":
        return "skipped_unsupported"
    return _ERROR_CODE_TO_COPY_STATUS.get(str(item.get("error_code") or ""), "write_error")


def _load_json_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    try:
        loaded = json.loads(str(value))
    except (TypeError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _root_list(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    roots: list[dict[str, str]] = []
    for item in value:
        if isinstance(item, dict) and item.get("path"):
            roots.append({"path": str(item["path"]), "label": str(item.get("label") or item["path"])})
    return roots


__all__ = [
    "COPY_JOB_KIND",
    "COPY_STAGE",
    "copy_terminal_status_from_items",
    "public_copy_item_from_runtime",
    "public_copy_job_from_runtime",
    "runtime_item_from_copy_source",
    "runtime_item_from_retry_source",
    "runtime_update_from_copy_result",
    "write_runtime_copy_report",
]
