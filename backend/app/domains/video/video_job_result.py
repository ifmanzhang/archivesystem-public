from __future__ import annotations

import json
from typing import Any

from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.domains.video.video_dtos import VideoStageResult


def video_job_result(conn, job_id: str) -> VideoStageResult:
    """Return the stable video workflow result shape from the canonical runtime."""
    job = JobRuntimeService(conn).get_job(job_id)
    progress = _json_dict(job.get("progress_json"))
    processed = _int(progress.get("processed_files"), job.get("processed_items"))
    updated = _int(progress.get("updated_assets"), job.get("success_items"))
    failed = _int(progress.get("failed_files"), job.get("failed_items"))
    skipped = _int(progress.get("skipped_files"), job.get("skipped_items"))
    return {
        "job_id": str(job.get("job_id") or ""),
        "root_id": str(job.get("root_id") or ""),
        "job_type": str(job.get("job_kind") or ""),
        "status": str(job.get("status") or ""),
        "scan_phase": str(job.get("phase") or ""),
        "total_files": int(job.get("total_items") or 0),
        "processed_files": processed,
        "updated_assets": updated,
        "failed_files": failed,
        "skipped_files": skipped,
        "error_message": job.get("error_message"),
    }


def video_progress_payload(
    *,
    processed: int,
    updated: int,
    failed: int,
    skipped: int,
    detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        **(detail or {}),
        "processed_files": max(0, int(processed)),
        "updated_assets": max(0, int(updated)),
        "failed_files": max(0, int(failed)),
        "skipped_files": max(0, int(skipped)),
    }


def _json_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    try:
        decoded = json.loads(str(value))
    except (TypeError, ValueError):
        return {}
    return decoded if isinstance(decoded, dict) else {}


def _int(primary: Any, fallback: Any) -> int:
    try:
        return max(0, int(primary if primary is not None else fallback or 0))
    except (TypeError, ValueError):
        return 0


__all__ = ["video_job_result", "video_progress_payload"]
