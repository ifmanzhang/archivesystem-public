from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from backend.app.domains.jobs.failure_classifier import classify_failure
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.domains.jobs.runtime.status import canonical_item_status
from backend.app.domains.jobs.worker_control import job_safe_boundary_decision
from backend.app.dtos.job import JobProgressPayload
from backend.app.infrastructure.sqlite.transactions import transaction


@dataclass(slots=True)
class JobManager:
    """Compatibility-shaped command gateway backed only by canonical runtime."""

    conn: Any

    def list_jobs(self, *, limit: int = 50) -> list[dict[str, Any]]:
        return JobRuntimeService(self.conn).list_jobs(limit=limit)

    def pause(self, job_id: str) -> dict[str, Any]:
        with transaction(self.conn, mode="IMMEDIATE"):
            return JobRuntimeService(self.conn).request_pause(job_id)

    def resume(self, job_id: str) -> dict[str, Any]:
        with transaction(self.conn, mode="IMMEDIATE"):
            return JobRuntimeService(self.conn).request_resume(job_id)

    def cancel(self, job_id: str) -> dict[str, Any]:
        with transaction(self.conn, mode="IMMEDIATE"):
            return JobRuntimeService(self.conn).request_cancel(job_id)

    def insert_items(self, job_id: str, stage: str, rows: Iterable[dict[str, Any]]) -> None:
        runtime = JobRuntimeService(self.conn)
        pending: list[dict[str, Any]] = []
        for row in rows:
            asset_id = _safe_text(row.get("asset_id"))
            relative_path = _safe_text(row.get("relative_path"))
            if not asset_id and not relative_path:
                raise ValueError("job item requires asset_id or relative_path")
            if runtime.find_item(job_id, stage=stage, asset_id=asset_id, relative_path=relative_path):
                continue
            status = canonical_item_status(row.get("status") or "pending")
            payload: dict[str, Any] = {
                "asset_id": asset_id,
                "relative_path": relative_path,
                "status": status,
                "total_units": max(0, int(row.get("total_units") or 0)),
                "processed_units": max(0, int(row.get("processed_units") or 0)),
                "diagnostic": row.get("diagnostic") or {},
            }
            error_message = _safe_text(row.get("error_message"))
            if error_message is not None:
                payload["error_message"] = error_message
            if status in {"failed", "cancelled", "skipped"}:
                payload.update(classify_failure(error_message, status=status).as_update())
            pending.append(payload)
        if pending:
            runtime.add_items(job_id, stage, pending, actor="job-manager")

    def update_item(
        self,
        *,
        job_id: str,
        stage: str,
        asset_id: str | None = None,
        relative_path: str | None = None,
        status: str,
        processed_units: int | None = None,
        total_units: int | None = None,
        diagnostic: JobProgressPayload | None = None,
        error_message: str | None = None,
    ) -> None:
        runtime = JobRuntimeService(self.conn)
        safe_asset_id = _safe_text(asset_id)
        safe_relative_path = _safe_text(relative_path)
        item = runtime.find_item(
            job_id,
            stage=stage,
            asset_id=safe_asset_id,
            relative_path=safe_relative_path,
        )
        if item is None:
            self.insert_items(
                job_id,
                stage,
                [
                    {
                        "asset_id": safe_asset_id,
                        "relative_path": safe_relative_path,
                        "status": "pending",
                        "total_units": total_units or 0,
                    }
                ],
            )
            item = runtime.find_item(
                job_id,
                stage=stage,
                asset_id=safe_asset_id,
                relative_path=safe_relative_path,
            )
        if item is None:
            return
        canonical_status = canonical_item_status(status)
        failure: dict[str, Any] = {}
        if canonical_status in {"failed", "cancelled", "skipped"}:
            failure = classify_failure(error_message, status=canonical_status).as_update()
        runtime.update_item(
            item["item_id"],
            status=canonical_status,
            processed_units=processed_units,
            total_units=total_units,
            diagnostic=diagnostic or {},
            error_message=error_message,
            actor="job-manager",
            **failure,
        )

    def heartbeat(
        self,
        job_id: str,
        *,
        scan_phase: str | None = None,
        processed_files: int | None = None,
        total_files: int | None = None,
        success_files: int | None = None,
        failed_files: int | None = None,
        skipped_files: int | None = None,
        progress: JobProgressPayload | None = None,
    ) -> None:
        JobRuntimeService(self.conn).heartbeat(
            job_id,
            phase=scan_phase,
            processed_items=processed_files,
            total_items=total_files,
            success_items=success_files,
            failed_items=failed_files,
            skipped_items=skipped_files,
            progress=progress,
        )

    def should_stop_at_safe_boundary(self, job_id: str, *, phase: str | None = None) -> bool:
        return bool(job_safe_boundary_decision(self.conn, job_id, phase=phase)["should_stop"])


def _safe_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    return str(value)


__all__ = ["JobManager"]
