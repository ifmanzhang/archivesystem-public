from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from backend.app.core.config import Settings
from backend.app.core.ids import new_id
from backend.app.domains.copy_verify.copy_verify_reports import write_json_report
from backend.app.dtos.diagnostics import DiagnosticReportSaveDto
from backend.app.maintenance.diagnostics_plan_store import _utc_now


def save_diagnostic_report(
    *,
    settings: Settings,
    report: dict[str, Any],
    desktop_status: dict[str, Any] | None = None,
) -> DiagnosticReportSaveDto:
    created_at = _utc_now()
    safe_stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    report_name = f"diagnostics_{safe_stamp}_{new_id()[:8]}.json"
    report_path = settings.reports_dir / "diagnostics" / report_name
    checks = report.get("checks") if isinstance(report, dict) else []
    summary = _human_summary(report)
    payload = {
        "created_at": created_at,
        "summary": summary,
        "desktop_status": desktop_status or {},
        "report": report,
        "report_path": str(report_path.resolve()),
        "check_count": len(checks) if isinstance(checks, list) else 0,
    }
    write_json_report(report_path, payload)
    return {"report_name": report_name, "report_path": str(report_path.resolve()), "created_at": created_at}


def _human_summary(report: dict[str, Any]) -> str:
    checks = report.get("checks", []) if isinstance(report, dict) else []
    counts = {"ok": 0, "warning": 0, "error": 0, "unknown": 0}
    if isinstance(checks, list):
        for check in checks:
            if isinstance(check, dict):
                status = str(check.get("status") or "unknown")
                counts[status if status in counts else "unknown"] += 1
    return (
        f"诊断完成：overall_status={report.get('overall_status', 'unknown')}，"
        f"ok={counts['ok']}，warning={counts['warning']}，error={counts['error']}，unknown={counts['unknown']}。"
    )
