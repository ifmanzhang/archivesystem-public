from __future__ import annotations

import json
import time
from typing import Any, Callable

from backend.app.dtos.lifecycle import JobLifecycleDecision
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.domains.jobs.worker_control import job_safe_boundary_decision


_JOB_PROGRESS_LAST_WRITE: dict[str, tuple[float, int, int, int, int, str]] = {}
_JOB_PROGRESS_START: dict[str, float] = {}
_JOB_PROGRESS_CONTEXT: dict[str, dict[str, Any]] = {}
_JOB_PROGRESS_MIN_INTERVAL_SECONDS = 0.35


def _progress_context(conn, job_id: str) -> dict[str, Any]:
    if job_id in _JOB_PROGRESS_CONTEXT:
        return _JOB_PROGRESS_CONTEXT[job_id]
    row = conn.execute("SELECT folder_path, progress_json FROM jobs WHERE job_id=?", (job_id,)).fetchone()
    context: dict[str, Any] = {}
    if row and row["progress_json"]:
        try:
            progress = json.loads(row["progress_json"])
        except (TypeError, json.JSONDecodeError):
            progress = {}
        if isinstance(progress, dict) and "target_folder_path" in progress:
            context["target_folder_path"] = str(progress.get("target_folder_path") or "")
    if row and row.get("folder_path") is not None:
        context["target_folder_path"] = str(row.get("folder_path") or "")
    _JOB_PROGRESS_CONTEXT[job_id] = context
    return context


def embedder_batch_size(embedder) -> int:
    size = getattr(embedder, "batch_size", None)
    if isinstance(size, int) and size > 0:
        return size
    device_name = getattr(embedder, "device_name", "cpu")
    if device_name == "cuda":
        return 16
    if device_name == "auto":
        try:
            import torch

            return 16 if torch.cuda.is_available() else 1
        except Exception:
            return 1
    effective = getattr(embedder, "_effective_batch_size", None)
    if callable(effective):
        try:
            return max(1, int(effective()))
        except Exception:
            return 1
    return 1


def update_job(conn, job_id: str, stats: Any, *, phase: str | None = None, force: bool = False) -> None:
    now = time.monotonic()
    started_at = _JOB_PROGRESS_START.setdefault(job_id, now)
    elapsed = max(0.0, now - started_at)
    current_rate = (stats.processed_files / elapsed) if elapsed > 0 and stats.processed_files > 0 else 0.0
    eta_seconds = None
    if current_rate > 0 and stats.total_files > stats.processed_files:
        eta_seconds = max(0, int((stats.total_files - stats.processed_files) / current_rate))
    progress_payload = {
        "phase": phase or "",
        "total_items": stats.total_files,
        "processed_items": stats.processed_files,
        "success_items": max(0, stats.processed_files - stats.failed_files - stats.skipped_files),
        "created_assets": stats.created_assets,
        "updated_assets": stats.updated_assets,
        "failed_items": stats.failed_files,
        "skipped_items": stats.skipped_files,
        "current_rate": current_rate,
        "eta_seconds": eta_seconds,
        "elapsed_seconds": int(elapsed),
    }
    progress_payload.update(_progress_context(conn, job_id))
    progress_json = json.dumps(
        progress_payload,
        ensure_ascii=False,
        sort_keys=True,
    )
    snapshot = (
        stats.total_files,
        stats.processed_files,
        stats.updated_assets,
        stats.failed_files,
        phase or "",
    )
    last = _JOB_PROGRESS_LAST_WRITE.get(job_id)
    if not force and last is not None:
        last_time, *last_snapshot = last
        if tuple(last_snapshot) == snapshot or now - last_time < _JOB_PROGRESS_MIN_INTERVAL_SECONDS:
            return
    JobRuntimeService(conn).heartbeat(
        job_id,
        phase=phase,
        total_items=stats.total_files,
        processed_items=stats.processed_files,
        success_items=max(0, int(stats.processed_files) - int(stats.failed_files) - int(stats.skipped_files)),
        failed_items=stats.failed_files,
        skipped_items=stats.skipped_files,
        progress=json.loads(progress_json),
    )
    conn.commit()
    _JOB_PROGRESS_LAST_WRITE[job_id] = (now, *snapshot)


def job_lifecycle_decision(
    conn,
    job_id: str,
    *,
    phase: str | None = None,
    safe_boundary: str = "scanner-progress",
    before_cancel: Callable[[], None] | None = None,
) -> JobLifecycleDecision:
    return job_safe_boundary_decision(
        conn,
        job_id,
        phase=phase,
        safe_boundary=safe_boundary,
        before_cancel=before_cancel,
    )


def job_cancel_requested(conn, job_id: str) -> bool:
    return bool(job_lifecycle_decision(conn, job_id)["should_stop"])


def prioritize_rows(rows, priority_ids: list[str] | None, *, key: str):
    if not priority_ids:
        return rows
    priority = {asset_id: index for index, asset_id in enumerate(priority_ids)}
    return sorted(rows, key=lambda row: (priority.get(row[key], len(priority)), row["relative_path"]))


def utc_now(conn) -> str:
    return str(conn.execute("SELECT CURRENT_TIMESTAMP AS now").fetchone()["now"])
