from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends

from backend.app.app_host.error_handlers import create_api_router
from backend.app.api_models import (
    ArchivePackageExecuteRequest,
    ArchivePackagePlanResponse,
    ArchivePackageRestorePreflightRequest,
    ArchivePackageRestorePreflightResponse,
)
from ..api_domain_services import StorageApiService


def create_archive_packages_router(
    require_storage_service: Callable[[], StorageApiService],
) -> APIRouter:
    router = create_api_router()

    @router.post("/api/archive-packages/plan", response_model=ArchivePackagePlanResponse)
    def api_archive_package_plan(
        svc: StorageApiService = Depends(require_storage_service),
    ) -> dict[str, Any]:
        return svc.create_archive_package_plan()

    @router.post("/api/archive-packages/execute", response_model=ArchivePackagePlanResponse)
    def api_archive_package_execute(
        payload: ArchivePackageExecuteRequest,
        svc: StorageApiService = Depends(require_storage_service),
    ) -> dict[str, Any]:
        return svc.execute_archive_package_plan(payload.plan_id, payload.plan_hash)

    @router.post("/api/archive-packages/restore-preflight", response_model=ArchivePackageRestorePreflightResponse)
    def api_archive_package_restore_preflight(
        payload: ArchivePackageRestorePreflightRequest,
        svc: StorageApiService = Depends(require_storage_service),
    ) -> dict[str, Any]:
        return svc.archive_package_restore_preflight(payload.package_path)

    return router


__all__ = ["create_archive_packages_router"]
