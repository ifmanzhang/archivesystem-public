from __future__ import annotations

from pathlib import Path
import subprocess
from typing import Any

from backend.app.core.config import Settings
from backend.app.domains.storage.storage_readiness import expire_transient_plans
from backend.app.dtos.diagnostics import (
    DiagnosticCheckDto,
    DiagnosticReportDto,
)
from backend.app.maintenance.diagnostics_checks import (
    _backend_checks,
    _desktop_check,
    _model_checks,
    _overall_status,
    _qdrant_checks,
    _storage_checks,
    _tool_check,
    _tool_checks,
    _video_checks,
)
from backend.app.maintenance.diagnostics_action_plans import (
    diagnostic_actions,
    plan_model_cache_reset,
    plan_orphan_qdrant_collections,
    plan_storage_maintenance,
    plan_unused_derived_data,
)
from backend.app.maintenance.diagnostics_action_execution import execute_stored_diagnostic_plan
from backend.app.maintenance.diagnostics_model_cache import (
    _assert_model_cache_delete_allowed,
)
from backend.app.maintenance.diagnostics_plan_store import (
    _utc_now,
)
from backend.app.maintenance.diagnostics_reports import save_diagnostic_report
from backend.app.maintenance.diagnostics_job_guard import ACTIVE_JOB_STATUSES, ensure_no_active_jobs
from backend.app.infrastructure.sqlite.transactions import transaction


def build_diagnostic_report(
    *,
    settings: Settings,
    conn,
    vector_store: Any,
    model_id: str,
    desktop_status: dict[str, Any] | None = None,
) -> DiagnosticReportDto:
    with transaction(conn):
        expired_plans = expire_transient_plans(conn)
    checks: list[DiagnosticCheckDto] = []
    checks.extend(_backend_checks(settings=settings, desktop_status=desktop_status))
    checks.extend(_storage_checks(settings=settings, conn=conn, vector_store=vector_store, model_id=model_id, expired_plans=expired_plans))
    checks.extend(_qdrant_checks(settings=settings, conn=conn, vector_store=vector_store))
    checks.extend(_tool_checks(settings=settings))
    checks.extend(_model_checks(settings=settings))
    checks.extend(_video_checks(settings=settings))
    if desktop_status is not None:
        checks.append(_desktop_check(desktop_status))
    return {
        "generated_at": _utc_now(),
        "overall_status": _overall_status(checks),
        "checks": checks,
        "actions": diagnostic_actions(),
    }


def assert_model_cache_delete_allowed(settings: Settings, path: Path, kind: str) -> None:
    _assert_model_cache_delete_allowed(settings, path.resolve(), kind)
