from __future__ import annotations

import json
import sqlite3
from typing import Any, Iterable

from backend.app.domains.jobs.failure_classifier import classify_failure
from backend.app.domains.jobs.runtime import TERMINAL_JOB_STATUSES, JobRuntimeService
from backend.app.infrastructure.sqlite.transactions import transaction


def start_plan_runtime_job(
    conn: sqlite3.Connection,
    *,
    job_id: str,
    job_kind: str,
    phase: str,
    root_id: str | None = None,
    folder_path: str | None = None,
    scope: dict[str, Any] | None = None,
    options: dict[str, Any] | None = None,
    progress: dict[str, Any] | None = None,
) -> dict[str, Any]:
    runtime = JobRuntimeService(conn)
    if not runtime.job_exists(job_id):
        runtime.create_job(
            job_id=job_id,
            job_kind=job_kind,
            phase=phase,
            root_id=root_id,
            folder_path=folder_path,
            scope=scope,
            options=options,
            progress=progress,
            actor="plan-runtime",
        )
    else:
        runtime.configure_job(
            job_id,
            phase=phase,
            root_id=root_id,
            folder_path=folder_path,
            scope=scope,
            options=options,
            progress=progress,
            actor="plan-runtime",
        )
    job = runtime.get_job(job_id)
    if job["status"] in {"queued", "paused"}:
        return runtime.start_job(job_id, phase=phase, actor="plan-runtime")
    if job["status"] == "running":
        return runtime.heartbeat(job_id, phase=phase, progress=progress)
    return job


def finish_plan_runtime_job(
    conn: sqlite3.Connection,
    *,
    job_id: str,
    status: str,
    phase: str,
    error_message: str | None = None,
    failed_items: Iterable[dict[str, Any]] = (),
    result_path: str | None = None,
    report_path: str | None = None,
) -> dict[str, Any] | None:
    runtime = JobRuntimeService(conn)
    if not runtime.job_exists(job_id):
        return None
    with transaction(conn, mode="IMMEDIATE"):
        job = runtime.get_job(job_id)
        if job["status"] == "cancelling":
            return runtime.finish_job(
                job_id,
                status="cancelled",
                phase="cancelled",
                actor="plan-runtime",
            )
        if job["status"] in TERMINAL_JOB_STATUSES:
            return job
        failed_payloads = [_failed_plan_item(item) for item in failed_items]
        if failed_payloads:
            runtime.add_items(job_id, phase, failed_payloads, actor="plan-runtime")
        if result_path or report_path:
            runtime.set_job_artifacts(job_id, result_path=result_path, report_path=report_path, actor="plan-runtime")
        failure = _job_failure_payload(status=status, error_message=error_message)
        return runtime.finish_job(
            job_id,
            status=status,
            phase=phase,
            error_message=error_message,
            actor="plan-runtime",
            **failure,
        )


def failed_item_from_error(*, kind: str, item_id: str, error: Any) -> dict[str, Any]:
    return {"kind": kind, "id": item_id, "error": str(error)}


def _failed_plan_item(item: dict[str, Any]) -> dict[str, Any]:
    kind = str(item.get("kind") or "item")
    item_id = str(item.get("id") or kind)
    error = str(item.get("error") or "plan item failed")
    classification = classify_failure(error, status="failed", context={"kind": kind, "item_id": item_id})
    return {
        "relative_path": item_id,
        "status": "failed",
        "source": {"kind": kind, "id": item_id},
        "error_code": classification.error_code,
        "error_message": error,
        "failure_category": classification.failure_category,
        "severity": classification.severity,
        "retryable": False,
        "requires_user_action": True,
        "diagnostic": {"failure": item},
    }


def _job_failure_payload(*, status: str, error_message: str | None) -> dict[str, Any]:
    if status not in {"failed", "completed_with_errors", "cancelled", "blocked", "expired"}:
        return {}
    classification = classify_failure(error_message or status, status=status)
    return {
        "error_code": classification.error_code,
        "failure_category": classification.failure_category,
        "severity": classification.severity,
        "retryable": False,
        "requires_user_action": True,
    }


def compact_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


__all__ = [
    "compact_json",
    "failed_item_from_error",
    "finish_plan_runtime_job",
    "start_plan_runtime_job",
]
