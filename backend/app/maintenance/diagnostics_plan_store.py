from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

from backend.app.core.config import Settings
from backend.app.core.ids import new_id
from backend.app.domains.copy_verify.copy_verify_reports import write_json_report
from backend.app.dtos.diagnostics import DiagnosticActionPlanDto


DIAGNOSTIC_PLAN_TTL_MINUTES = 20


def cleanup_diagnostic_plan_file(settings: Settings, plan_id: str) -> None:
    path = _diagnostic_plan_path(settings, plan_id)
    if path.exists():
        path.unlink()


def _new_diagnostic_plan(
    *,
    settings: Settings,
    action_id: str,
    destructive: bool,
    summary: str,
    matched_items: int,
    matched_bytes: int,
    payload: dict[str, Any],
    review: dict[str, Any] | None = None,
) -> DiagnosticActionPlanDto:
    expires_at = _plan_expires_at()
    public_plan: DiagnosticActionPlanDto = {
        "plan_id": new_id(),
        "plan_hash": _diagnostic_plan_hash(
            {
                "action_id": action_id,
                "destructive": destructive,
                "summary": summary,
                "matched_items": matched_items,
                "matched_bytes": matched_bytes,
                "payload": payload,
            }
        ),
        "action_id": action_id,
        "destructive": destructive,
        "summary": summary,
        "matched_items": matched_items,
        "matched_bytes": matched_bytes,
        "expires_at": expires_at,
        "status": "pending",
        **(review or {}),
    }
    stored = {**public_plan, "payload": payload}
    _diagnostic_plan_dir(settings).mkdir(parents=True, exist_ok=True)
    write_json_report(_diagnostic_plan_path(settings, public_plan["plan_id"]), stored)
    return public_plan


def _load_diagnostic_plan(settings: Settings, plan_id: str) -> dict[str, Any]:
    path = _diagnostic_plan_path(settings, plan_id)
    if not path.exists():
        raise ValueError("diagnostic plan not found")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("diagnostic plan is invalid")
    return payload


def _mark_diagnostic_plan_executed(settings: Settings, plan_id: str) -> None:
    path = _diagnostic_plan_path(settings, plan_id)
    if not path.exists():
        return
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, dict):
        payload["status"] = "completed"
        payload["executed_at"] = _utc_now()
        write_json_report(path, payload)


def _public_plan(plan: dict[str, Any]) -> DiagnosticActionPlanDto:
    public: DiagnosticActionPlanDto = {
        "plan_id": str(plan["plan_id"]),
        "plan_hash": str(plan["plan_hash"]),
        "action_id": str(plan["action_id"]),
        "destructive": bool(plan.get("destructive", True)),
        "summary": str(plan.get("summary") or ""),
        "matched_items": int(plan.get("matched_items", 0) or 0),
        "matched_bytes": int(plan.get("matched_bytes", 0) or 0),
        "expires_at": str(plan.get("expires_at") or ""),
        "status": str(plan.get("status") or "pending"),
    }
    for key in ("matched_types", "matched_groups", "sample_paths", "safety_notes", "will_delete_original_media"):
        if key in plan:
            public[key] = plan[key]
    return public


def _diagnostic_plan_dir(settings: Settings) -> Path:
    return settings.temp_dir / "diagnostic_plans"


def _diagnostic_plan_path(settings: Settings, plan_id: str) -> Path:
    safe_id = "".join(ch for ch in plan_id if ch.isalnum() or ch in {"-", "_"})
    if not safe_id:
        raise ValueError("diagnostic plan id is invalid")
    return _diagnostic_plan_dir(settings) / f"{safe_id}.json"


def _diagnostic_plan_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _plan_expires_at() -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=DIAGNOSTIC_PLAN_TTL_MINUTES)).strftime("%Y-%m-%d %H:%M:%S")


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
