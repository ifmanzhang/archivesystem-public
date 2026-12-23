from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends

from backend.app.app_host.error_handlers import create_api_router
from backend.app.api_models import (
    CleanupPlanResponse,
    StorageCleanupExecuteRequest,
    StorageCleanupPlanRequest,
    StorageHealthResponse,
    StorageMaintenanceRequest,
    StorageMaintenanceResponse,
    StorageReconcileResponse,
    StorageSummaryResponse,
)
from ..api_domain_services import StorageApiService


def create_storage_router(
    require_storage_service: Callable[[], StorageApiService],
) -> APIRouter:
    router = create_api_router()

    @router.get("/api/storage/summary", response_model=StorageSummaryResponse)
    def api_storage_summary(
        root_id: str | None = None,
        folder_path: str | None = None,
        svc: StorageApiService = Depends(require_storage_service),
    ) -> dict[str, Any]:
        return svc.storage_summary(root_id=root_id, folder_path=folder_path)

    @router.get("/api/storage/health", response_model=StorageHealthResponse)
    def api_storage_health(
        root_id: str | None = None,
        folder_path: str | None = None,
        svc: StorageApiService = Depends(require_storage_service),
    ) -> dict[str, Any]:
        return svc.storage_health(root_id=root_id, folder_path=folder_path)

    @router.get("/api/storage/reconcile", response_model=StorageReconcileResponse)
    def api_storage_reconcile(
        verify_vectors: bool = False,
        limit: int = 10000,
        svc: StorageApiService = Depends(require_storage_service),
    ) -> dict[str, Any]:
        return svc.storage_reconcile(verify_vectors=verify_vectors, limit=limit)

    @router.post("/api/storage/maintenance", response_model=StorageMaintenanceResponse)
    def api_storage_maintenance(
        payload: StorageMaintenanceRequest,
        svc: StorageApiService = Depends(require_storage_service),
    ) -> dict[str, Any]:
        return svc.run_storage_maintenance(
            keep_recent_jobs=payload.keep_recent_jobs,
            checkpoint=payload.checkpoint,
            vacuum=payload.vacuum,
            cleanup_temp_video_proxies=payload.cleanup_temp_video_proxies,
            cleanup_legacy_video_proxies=payload.cleanup_legacy_video_proxies,
        )

    @router.post("/api/storage/cleanup/plan", response_model=CleanupPlanResponse)
    def api_storage_cleanup_plan(
        payload: StorageCleanupPlanRequest,
        svc: StorageApiService = Depends(require_storage_service),
    ) -> dict[str, Any]:
        return svc.create_cleanup_plan(root_id=payload.root_id, folder_path=payload.folder_path, types=payload.types)

    @router.post("/api/storage/cleanup/execute", response_model=CleanupPlanResponse)
    def api_storage_cleanup_execute(
        payload: StorageCleanupExecuteRequest,
        svc: StorageApiService = Depends(require_storage_service),
    ) -> dict[str, Any]:
        return svc.execute_cleanup_plan(payload.plan_id, payload.plan_hash)

    return router
