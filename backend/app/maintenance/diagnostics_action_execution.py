from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import shutil
from typing import Any

from backend.app.core.config import Settings
from backend.app.domains.jobs.plan_runtime import failed_item_from_error, finish_plan_runtime_job, start_plan_runtime_job
from backend.app.dtos.diagnostics import DiagnosticActionPlanDto
from backend.app.maintenance.diagnostics_action_plans import (
    plan_model_cache_reset,
    plan_orphan_qdrant_collections,
    plan_unused_derived_data,
)
from backend.app.maintenance.diagnostics_derived_cleanup import _delete_unused_derived_files
from backend.app.maintenance.diagnostics_model_cache import _assert_model_cache_delete_allowed
from backend.app.maintenance.diagnostics_plan_store import (
    _load_diagnostic_plan,
    _mark_diagnostic_plan_executed,
    _public_plan,
    _utc_now,
    cleanup_diagnostic_plan_file,
)
from backend.app.infrastructure.sqlite.transactions import transaction


def execute_stored_diagnostic_plan(
    *,
    settings: Settings,
    conn,
    vector_store: Any,
    plan_id: str,
    plan_hash: str,
    selected_item_ids: list[str] | None = None,
    run_storage_maintenance: Callable[..., dict[str, Any]],
    ensure_no_active_jobs: Callable[[], None],
) -> DiagnosticActionPlanDto:
    plan = _load_diagnostic_plan(settings, plan_id)
    if plan.get("plan_hash") != plan_hash:
        raise ValueError("diagnostic plan hash mismatch")
    if plan.get("expires_at", "") < _utc_now():
        raise ValueError("diagnostic plan expired")
    ensure_no_active_jobs()
    action_id = str(plan["action_id"])
    with transaction(conn, mode="IMMEDIATE"):
        start_plan_runtime_job(
            conn,
            job_id=plan_id,
            job_kind="diagnostics_action",
            phase=action_id,
            scope={"plan_id": plan_id, "action_id": action_id},
            options={"selected_item_ids": selected_item_ids or []},
            progress={"matched_items": plan.get("matched_items", 0), "matched_bytes": plan.get("matched_bytes", 0)},
        )
    try:
        result = _execute_diagnostic_action_body(
            settings=settings,
            conn=conn,
            vector_store=vector_store,
            plan=plan,
            plan_hash=plan_hash,
            selected_item_ids=selected_item_ids,
            run_storage_maintenance=run_storage_maintenance,
        )
        with transaction(conn, mode="IMMEDIATE"):
            finish_plan_runtime_job(conn, job_id=plan_id, status="completed", phase="completed")
        return result
    except Exception as exc:
        try:
            with transaction(conn, mode="IMMEDIATE"):
                finish_plan_runtime_job(
                    conn,
                    job_id=plan_id,
                    status="failed",
                    phase="failed",
                    error_message=str(exc),
                    failed_items=[failed_item_from_error(kind="diagnostics_action", item_id=plan_id, error=exc)],
                )
        except Exception as record_error:
            exc.add_note(f"Failed to persist diagnostic action failure state: {record_error!r}")
            raise exc from record_error
        raise


def _execute_diagnostic_action_body(
    *,
    settings: Settings,
    conn,
    vector_store: Any,
    plan: dict[str, Any],
    plan_hash: str,
    selected_item_ids: list[str] | None,
    run_storage_maintenance: Callable[..., dict[str, Any]],
) -> DiagnosticActionPlanDto:
    plan_id = str(plan["plan_id"])
    action_id = str(plan["action_id"])
    if action_id == "run_storage_maintenance":
        payload = plan.get("payload", {})
        options = payload.get("options", {}) if isinstance(payload, dict) else {}
        result = run_storage_maintenance(
            keep_recent_jobs=int(options.get("keep_recent_jobs", 30)),
            checkpoint=bool(options.get("checkpoint", True)),
            vacuum=bool(options.get("vacuum", False)),
            cleanup_temp_video_proxies=bool(options.get("cleanup_temp_video_proxies", False)),
            cleanup_legacy_video_proxies=bool(options.get("cleanup_legacy_video_proxies", False)),
        )
        _mark_diagnostic_plan_executed(settings, plan_id)
        return {**_public_plan(plan), "status": "completed", "result": {"maintenance": result}}
    if action_id == "cleanup_derived_data":
        payload = plan.get("payload", {})
        types = payload.get("types", []) if isinstance(payload, dict) else []
        refreshed = plan_unused_derived_data(settings=settings, conn=conn, types=list(types))
        cleanup_diagnostic_plan_file(settings, refreshed["plan_id"])
        if refreshed["plan_hash"] != plan_hash:
            raise ValueError("diagnostic plan changed; refresh diagnostics and generate a new plan")
        deleted_paths = _delete_unused_derived_files(settings, conn, payload)
        _mark_diagnostic_plan_executed(settings, plan_id)
        return {**_public_plan(plan), "status": "completed", "result": {"deleted_paths": deleted_paths}}
    if action_id == "delete_orphan_qdrant_collections":
        refreshed = plan_orphan_qdrant_collections(settings=settings, conn=conn, vector_store=vector_store)
        cleanup_diagnostic_plan_file(settings, refreshed["plan_id"])
        if refreshed["plan_hash"] != plan_hash:
            raise ValueError("diagnostic plan changed; refresh diagnostics and generate a new plan")
        deleted: list[str] = []
        for collection in sorted((plan.get("payload") or {}).get("orphan_collections", [])):
            vector_store.delete_collection(collection)
            deleted.append(collection)
        _mark_diagnostic_plan_executed(settings, plan_id)
        return {**_public_plan(plan), "status": "completed", "result": {"deleted_collections": deleted}}
    if action_id == "reset_model_cache":
        refreshed = plan_model_cache_reset(settings=settings)
        cleanup_diagnostic_plan_file(settings, refreshed["plan_id"])
        if refreshed["plan_hash"] != plan_hash:
            raise ValueError("diagnostic plan changed; refresh diagnostics and generate a new plan")
        payload_targets = (plan.get("payload") or {}).get("targets", [])
        target_ids = {str(item.get("item_id") or "") for item in payload_targets if isinstance(item, dict)}
        if selected_item_ids is None:
            selected_ids = {str(item.get("item_id") or "") for item in payload_targets if isinstance(item, dict) and item.get("selectable")}
        else:
            selected_ids = {str(item_id) for item_id in selected_item_ids}
        if not selected_ids:
            raise ValueError("no model cache item selected")
        unknown_ids = selected_ids - target_ids
        if unknown_ids:
            raise ValueError(f"unknown model cache item selected: {sorted(unknown_ids)[0]}")
        deleted_paths = []
        for item in payload_targets:
            if str(item.get("item_id") or "") not in selected_ids:
                continue
            if not item.get("selectable"):
                raise ValueError(f"model cache item is not selectable: {item.get('item_id')}")
            kind = str(item.get("kind") or "")
            delete_paths = item.get("delete_paths") if isinstance(item.get("delete_paths"), list) else [item.get("path")]
            for raw_path in delete_paths:
                path = Path(str(raw_path or "")).resolve()
                _assert_model_cache_delete_allowed(settings, path, kind)
                if path.exists():
                    if path.is_dir() and not path.is_symlink():
                        shutil.rmtree(path)
                    else:
                        path.unlink()
                    deleted_paths.append(str(path))
        _mark_diagnostic_plan_executed(settings, plan_id)
        return {**_public_plan(plan), "status": "completed", "result": {"deleted_paths": deleted_paths}}
    raise ValueError(f"unsupported diagnostic action: {action_id}")
