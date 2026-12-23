from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends

from backend.app.api_models import (
    CanonicalJobItemResponse,
    CanonicalJobResponse,
    JobFailureSummaryResponse,
    JobItemsUpdatedResponse,
    JobRetryPlanPreviewResponse,
    RuntimeItemActionRequest,
    RuntimeJobCreateRequest,
    RuntimeJobItemCreateRequest,
    RuntimeRetryRequest,
)
from backend.app.domains.jobs.job_retry_dispatcher import retry_processing_job
from backend.app.domains.jobs.job_service import JobService
from backend.app.domains.jobs.runtime.status import PLAN_JOB_KINDS


def include_job_runtime_routes(
    router: APIRouter,
    require_job_service: Callable[[], JobService],
    require_copy_job_service: Callable[[], Any] | None = None,
    require_import_service: Callable[[], Any] | None = None,
    require_video_service: Callable[[], Any] | None = None,
    run_detached: Callable[[str, Callable[[], None]], None] | None = None,
) -> None:
    @router.post("/api/jobs", response_model=CanonicalJobResponse)
    def api_create_runtime_job(payload: RuntimeJobCreateRequest, svc: JobService = Depends(require_job_service)) -> dict[str, Any]:
        return svc.create_runtime_job(
            job_kind=payload.job_kind,
            phase=payload.phase,
            root_id=payload.root_id,
            asset_id=payload.asset_id,
            folder_path=payload.folder_path,
            scope=payload.scope,
            options=payload.options,
            total_items=payload.total_items,
            items=[item.model_dump() if hasattr(item, "model_dump") else item.dict() for item in payload.items],
        )

    @router.get("/api/jobs/{job_id}", response_model=CanonicalJobResponse)
    def api_runtime_job(job_id: str, svc: JobService = Depends(require_job_service)) -> dict[str, Any]:
        return svc.get_runtime_job(job_id)

    @router.get("/api/jobs/{job_id}/items", response_model=list[CanonicalJobItemResponse])
    def api_runtime_job_items(
        job_id: str,
        status: str | None = None,
        svc: JobService = Depends(require_job_service),
    ) -> list[dict[str, Any]]:
        return svc.list_runtime_items(job_id, status=status)

    @router.get("/api/jobs/{job_id}/failure-summary", response_model=JobFailureSummaryResponse)
    def api_runtime_job_failure_summary(job_id: str, svc: JobService = Depends(require_job_service)) -> dict[str, Any]:
        return svc.runtime_failure_summary(job_id)

    @router.get("/api/jobs/{job_id}/retry-plan", response_model=JobRetryPlanPreviewResponse)
    def api_runtime_job_retry_plan(
        job_id: str,
        mode: str = "retry_all_retryable",
        svc: JobService = Depends(require_job_service),
    ) -> dict[str, Any]:
        return svc.runtime_retry_plan_preview(job_id, mode=mode)

    @router.post("/api/jobs/{job_id}/retry", response_model=CanonicalJobResponse)
    def api_retry_runtime_job(
        job_id: str,
        payload: RuntimeRetryRequest,
        svc: JobService = Depends(require_job_service),
    ) -> dict[str, Any]:
        source_job = svc.get_runtime_job(job_id)
        if source_job["job_kind"] == "copy_verify" and require_copy_job_service is not None:
            copy_job = require_copy_job_service().retry_job(
                job_id,
                mode=payload.mode,
                item_ids=payload.item_ids,
                policy={"force": payload.force, "note": payload.note},
            )
            return svc.get_runtime_job(copy_job["job_id"])
        if (
            source_job["job_kind"] in {"scan", "metadata", "thumbnail", "embedding", "video"}
            and require_import_service is not None
            and require_video_service is not None
            and run_detached is not None
        ):
            return retry_processing_job(
                job_id,
                jobs=svc,
                imports=require_import_service(),
                videos=require_video_service(),
                run_detached=run_detached,
                mode=payload.mode,
                item_ids=payload.item_ids,
                policy={"force": payload.force, "note": payload.note},
            )
        if source_job["job_kind"] in PLAN_JOB_KINDS:
            raise ValueError(f"retry is not wired for job kind {source_job['job_kind']}")
        return svc.retry_runtime_job(
            job_id,
            mode=payload.mode,
            item_ids=payload.item_ids,
            policy={"force": payload.force, "note": payload.note},
        )

    @router.post("/api/jobs/{job_id}/items/ignore", response_model=JobItemsUpdatedResponse)
    def api_ignore_runtime_job_items(
        job_id: str,
        payload: RuntimeItemActionRequest,
        svc: JobService = Depends(require_job_service),
    ) -> dict[str, Any]:
        return svc.ignore_runtime_items(job_id, payload.item_ids)

    @router.post("/api/jobs/{job_id}/items/resolve", response_model=JobItemsUpdatedResponse)
    def api_resolve_runtime_job_items(
        job_id: str,
        payload: RuntimeItemActionRequest,
        svc: JobService = Depends(require_job_service),
    ) -> dict[str, Any]:
        return svc.resolve_runtime_items(job_id, payload.item_ids)


__all__ = ["include_job_runtime_routes"]
