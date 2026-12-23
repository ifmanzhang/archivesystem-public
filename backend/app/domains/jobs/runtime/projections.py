from __future__ import annotations

import json
from typing import Any

from backend.app.dtos.job import JobRow, JobRunResult
from backend.app.domains.jobs.runtime.status import compatibility_job_status


def runtime_job_to_job_row(job: dict[str, Any]) -> JobRow:
    return {
        "job_id": str(job.get("job_id") or ""),
        "root_id": str(job.get("root_id") or ""),
        "job_type": str(job.get("job_kind") or ""),
        "status": compatibility_job_status(job.get("status")),
        "scan_phase": str(job.get("phase") or ""),
        "total_files": int(job.get("total_items") or 0),
        "processed_files": int(job.get("processed_items") or 0),
        "error_message": job.get("error_message"),
    }


def runtime_job_to_run_result(job: dict[str, Any]) -> JobRunResult:
    progress = _json_dict(job.get("progress_json"))
    return {
        "root_id": str(job.get("root_id") or ""),
        "job_id": str(job.get("job_id") or ""),
        "status": str(job.get("status") or ""),
        "total_files": int(job.get("total_items") or 0),
        "processed_files": int(job.get("processed_items") or 0),
        "updated_assets": int(progress.get("updated_assets", job.get("success_items") or 0) or 0),
        "failed_files": int(job.get("failed_items") or 0),
        "skipped_files": int(job.get("skipped_items") or 0),
        "error_message": job.get("error_message"),
    }


def _json_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    try:
        parsed = json.loads(str(value))
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


__all__ = ["runtime_job_to_job_row", "runtime_job_to_run_result"]
