from __future__ import annotations

from typing import Callable

from fastapi import APIRouter, Depends, Response
from fastapi.responses import FileResponse

from backend.app.app_host.error_handlers import create_api_router
from backend.app.app_host.openapi_responses import binary_response_docs
from backend.app.api_models import (
    ImportPreflightExecuteRequest,
    ImportPreflightExecuteResponse,
    ImportPreflightGroupResponse,
    ImportPreflightPlanRequest,
    ImportPreflightPlanResponse,
)
from backend.app.domains.import_preflight.import_preflight_service import ImportPreflightService
from backend.app.domains.jobs.job_service import JobService
from backend.app.import_service import ImportService


def create_import_preflight_router(
    require_import_preflight_service: Callable[[], ImportPreflightService],
    require_job_service: Callable[[], JobService],
    require_import_service: Callable[[], ImportService],
    run_detached: Callable[[str, Callable[[], None]], None],
) -> APIRouter:
    router = create_api_router()

    @router.post("/api/import-preflight/plan", response_model=ImportPreflightPlanResponse)
    def api_import_preflight_plan(
        payload: ImportPreflightPlanRequest,
        svc: ImportPreflightService = Depends(require_import_preflight_service),
    ) -> dict:
        return svc.create_plan(
            root_path=payload.root_path,
            media_types=payload.media_types,
            include_jpegs=payload.include_jpegs,
            dedupe_strategy=payload.dedupe_strategy,
        )

    @router.post("/api/import-preflight/execute", response_model=ImportPreflightExecuteResponse)
    def api_import_preflight_execute(
        payload: ImportPreflightExecuteRequest,
        svc: ImportPreflightService = Depends(require_import_preflight_service),
        jobs: JobService = Depends(require_job_service),
        imports: ImportService = Depends(require_import_service),
    ) -> dict:
        return svc.execute_plan(
            plan_id=payload.plan_id,
            plan_hash=payload.plan_hash,
            update_changed_files=payload.update_changed_files,
            jobs=jobs,
            imports=imports,
            run_detached=run_detached,
        )

    @router.get(
        "/api/import-preflight/items/{item_id}/preview",
        response_class=Response,
        responses=binary_response_docs("image/*", include_no_content=True),
    )
    def api_import_preflight_item_preview(
        item_id: str,
        svc: ImportPreflightService = Depends(require_import_preflight_service),
    ):
        preview = svc.item_preview_file(item_id)
        if preview is None:
            return Response(status_code=204, headers={"Cache-Control": "no-store, max-age=0"})
        file_path, media_type = preview
        return FileResponse(file_path, media_type=media_type, headers={"Cache-Control": "no-store, max-age=0"})

    @router.get(
        "/api/import-preflight/plans/{plan_id}/groups/{category}",
        response_model=ImportPreflightGroupResponse,
    )
    def api_import_preflight_group(
        plan_id: str,
        category: str,
        offset: int = 0,
        limit: int = 80,
        svc: ImportPreflightService = Depends(require_import_preflight_service),
    ) -> dict:
        return svc.plan_group(plan_id, category, offset=offset, limit=limit)

    return router
