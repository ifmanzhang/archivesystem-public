from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from backend.app.app_host.error_handlers import create_api_router
from backend.app.api_models import (
    AdjustmentCopyRequest,
    AdjustmentBatchResponse,
    AdjustmentPresetApplyRequest,
    AdjustmentPresetCreateRequest,
    AdjustmentPresetDeleteResponse,
    AdjustmentPresetResponse,
    AdjustmentPresetUpdateRequest,
    ImageAdjustmentsRequest,
)
from backend.app.domains.assets.adjustment_presets import AdjustmentPresetService


def create_adjustment_presets_router(
    require_archive_service: Callable[[], Any],
) -> APIRouter:
    router = create_api_router()

    def require_service(archive=Depends(require_archive_service)) -> AdjustmentPresetService:
        return AdjustmentPresetService(settings=archive.settings, lock=archive._lock, require_conn=archive.require_conn)

    @router.get("/api/adjustment-presets", response_model=list[AdjustmentPresetResponse])
    def api_list_adjustment_presets(svc: AdjustmentPresetService = Depends(require_service)) -> list[dict[str, Any]]:
        return svc.list_presets()

    @router.post("/api/adjustment-presets", response_model=AdjustmentPresetResponse)
    def api_create_adjustment_preset(
        payload: AdjustmentPresetCreateRequest,
        svc: AdjustmentPresetService = Depends(require_service),
    ) -> dict[str, Any]:
        return svc.create_preset(payload.name, _payload_dict(payload.adjustments))

    @router.get("/api/adjustment-presets/{preset_id}", response_model=AdjustmentPresetResponse)
    def api_get_adjustment_preset(preset_id: str, svc: AdjustmentPresetService = Depends(require_service)) -> dict[str, Any]:
        return svc.get_preset(preset_id)

    @router.put("/api/adjustment-presets/{preset_id}", response_model=AdjustmentPresetResponse)
    def api_update_adjustment_preset(
        preset_id: str,
        payload: AdjustmentPresetUpdateRequest,
        svc: AdjustmentPresetService = Depends(require_service),
    ) -> dict[str, Any]:
        adjustments = _payload_dict(payload.adjustments) if payload.adjustments else None
        return svc.update_preset(preset_id, name=payload.name, adjustments=adjustments)

    @router.delete("/api/adjustment-presets/{preset_id}", response_model=AdjustmentPresetDeleteResponse)
    def api_delete_adjustment_preset(preset_id: str, svc: AdjustmentPresetService = Depends(require_service)) -> dict[str, Any]:
        return svc.delete_preset(preset_id)

    @router.post("/api/adjustment-presets/{preset_id}/apply-to", response_model=AdjustmentBatchResponse)
    def api_apply_adjustment_preset(
        preset_id: str,
        payload: AdjustmentPresetApplyRequest,
        svc: AdjustmentPresetService = Depends(require_service),
    ) -> dict[str, Any]:
        return svc.apply_preset_to_assets(preset_id, payload.target_asset_ids)

    @router.post("/api/asset-adjustments/copy", response_model=AdjustmentBatchResponse)
    def api_copy_asset_adjustments(
        payload: AdjustmentCopyRequest,
        svc: AdjustmentPresetService = Depends(require_service),
    ) -> dict[str, Any]:
        return svc.copy_adjustments(payload.source_asset_id, payload.target_asset_ids)

    return router


def _payload_dict(payload: BaseModel) -> dict[str, Any]:
    model_dump = getattr(payload, "model_dump", None)
    if callable(model_dump):
        return model_dump()
    return payload.dict()


__all__ = ["create_adjustment_presets_router"]
