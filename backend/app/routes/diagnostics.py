from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends

from backend.app.app_host.error_handlers import create_api_router
from backend.app.api_models import (
    DiagnosticActionExecuteRequest,
    DiagnosticActionPlanRequest,
    DiagnosticActionPlanResponse,
    DiagnosticReportResponse,
    DiagnosticReportSaveRequest,
    DiagnosticReportSaveResponse,
)
from ..api_domain_services import DiagnosticsApiService


def create_diagnostics_router(
    require_diagnostics_service: Callable[[], DiagnosticsApiService],
) -> APIRouter:
    router = create_api_router()

    @router.get("/api/diagnostics", response_model=DiagnosticReportResponse)
    def api_diagnostics(
        svc: DiagnosticsApiService = Depends(require_diagnostics_service),
    ) -> dict[str, Any]:
        return svc.diagnostic_report()

    @router.post("/api/diagnostics/actions/{action_id}/plan", response_model=DiagnosticActionPlanResponse)
    def api_diagnostic_action_plan(
        action_id: str,
        payload: DiagnosticActionPlanRequest | None = None,
        svc: DiagnosticsApiService = Depends(require_diagnostics_service),
    ) -> dict[str, Any]:
        body = payload or DiagnosticActionPlanRequest()
        return svc.plan_diagnostic_action(
            action_id,
            root_id=body.root_id,
            folder_path=body.folder_path,
            types=body.types,
            vacuum=body.vacuum,
        )

    @router.post("/api/diagnostics/actions/{action_id}/execute", response_model=DiagnosticActionPlanResponse)
    def api_diagnostic_action_execute(
        action_id: str,
        payload: DiagnosticActionExecuteRequest,
        svc: DiagnosticsApiService = Depends(require_diagnostics_service),
    ) -> dict[str, Any]:
        return svc.execute_diagnostic_action(
            action_id,
            plan_id=payload.plan_id,
            plan_hash=payload.plan_hash,
            selected_item_ids=payload.selected_item_ids,
        )

    @router.post("/api/diagnostics/reports", response_model=DiagnosticReportSaveResponse)
    def api_diagnostic_report_save(
        payload: DiagnosticReportSaveRequest,
        svc: DiagnosticsApiService = Depends(require_diagnostics_service),
    ) -> dict[str, Any]:
        return svc.save_diagnostic_report(report=payload.report, desktop_status=payload.desktop_status)

    return router
