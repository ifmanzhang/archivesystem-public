from __future__ import annotations

import threading
from typing import Any, Callable, Mapping

from backend.app.core.config import Settings
from ..dtos.diagnostics import DiagnosticActionPlanDto, DiagnosticReportDto, DiagnosticReportSaveDto
from ..dtos.storage import StorageCleanupPlanDto
from ..maintenance.diagnostics import (
    build_diagnostic_report,
    ensure_no_active_jobs as diagnostic_ensure_no_active_jobs,
    execute_stored_diagnostic_plan,
    plan_model_cache_reset,
    plan_orphan_qdrant_collections,
    plan_storage_maintenance,
    plan_unused_derived_data,
    save_diagnostic_report,
)


class DiagnosticsApiService:
    def __init__(
        self,
        *,
        settings: Settings,
        lock: threading.RLock,
        require_conn: Callable[[], Any],
        vector_store: Any,
        embedder: Any,
        ensure_no_active_jobs: Callable[..., None],
        maintenance_service: Callable[[], Any],
    ) -> None:
        self.settings = settings
        self._lock = lock
        self.require_conn = require_conn
        self.vector_store = vector_store
        self.embedder = embedder
        self.ensure_no_active_jobs = ensure_no_active_jobs
        self.maintenance_service = maintenance_service

    def diagnostic_report(self, *, desktop_status: Mapping[str, Any] | None = None) -> DiagnosticReportDto:
        with self._lock:
            return build_diagnostic_report(
                settings=self.settings,
                conn=self.require_conn(),
                vector_store=self.vector_store,
                model_id=self.embedder.model_id,
                desktop_status=dict(desktop_status) if desktop_status is not None else None,
            )

    def plan_diagnostic_action(
        self,
        action_id: str,
        *,
        root_id: str | None = None,
        folder_path: str | None = None,
        types: list[str] | None = None,
        vacuum: bool = False,
    ) -> DiagnosticActionPlanDto:
        with self._lock:
            conn = self.require_conn()
            if action_id == "run_storage_maintenance":
                return plan_storage_maintenance(settings=self.settings, conn=conn, vacuum=vacuum)
            if action_id == "cleanup_derived_data":
                return plan_unused_derived_data(settings=self.settings, conn=conn, types=types)
            if action_id == "delete_orphan_qdrant_collections":
                return plan_orphan_qdrant_collections(settings=self.settings, conn=conn, vector_store=self.vector_store)
            if action_id == "reset_model_cache":
                return plan_model_cache_reset(settings=self.settings)
            raise ValueError(f"unsupported diagnostic action: {action_id}")

    def execute_diagnostic_action(
        self,
        action_id: str,
        *,
        plan_id: str,
        plan_hash: str,
        selected_item_ids: list[str] | None = None,
    ) -> DiagnosticActionPlanDto:
        with self._lock:
            conn = self.require_conn()
            diagnostic_ensure_no_active_jobs(conn)
            return execute_stored_diagnostic_plan(
                settings=self.settings,
                conn=conn,
                vector_store=self.vector_store,
                plan_id=plan_id,
                plan_hash=plan_hash,
                selected_item_ids=selected_item_ids,
                run_storage_maintenance=self.maintenance_service().run_storage_maintenance,
                ensure_no_active_jobs=lambda: diagnostic_ensure_no_active_jobs(conn),
            )

    def save_diagnostic_report(
        self,
        *,
        report: Mapping[str, Any] | None = None,
        desktop_status: Mapping[str, Any] | None = None,
    ) -> DiagnosticReportSaveDto:
        actual_report = dict(report) if report is not None else self.diagnostic_report(desktop_status=desktop_status)
        return save_diagnostic_report(
            settings=self.settings,
            report=actual_report,
            desktop_status=dict(desktop_status) if desktop_status is not None else None,
        )


def _cleanup_plan_to_diagnostic(action_id: str, plan: StorageCleanupPlanDto) -> DiagnosticActionPlanDto:
    matched_items = (
        int(plan.get("artifact_files", 0) or 0)
        + int(plan.get("embedding_points", 0) or 0)
        + int(plan.get("scan_jobs", 0) or 0)
    )
    result: Any = {"cleanup": dict(plan)}
    if plan.get("audit_id"):
        result["audit_id"] = plan.get("audit_id")
    diagnostic: DiagnosticActionPlanDto = {
        "plan_id": plan["plan_id"],
        "plan_hash": plan["plan_hash"],
        "action_id": action_id,
        "destructive": True,
        "summary": "将清理所选范围内的派生数据；不会删除原始素材。",
        "matched_items": matched_items,
        "matched_bytes": int(plan.get("artifact_bytes", 0) or 0),
        "expires_at": str(plan.get("expires_at") or ""),
        "status": str(plan.get("status") or "pending"),
        "result": result,
        "error_message": plan.get("error_message"),
    }
    for key in ("matched_types", "matched_groups", "sample_paths", "safety_notes", "will_delete_original_media"):
        if key in plan:
            diagnostic[key] = plan[key]
    return diagnostic
