from __future__ import annotations

import asyncio
import json
from typing import Any, Callable

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from backend.app.app_host.error_handlers import create_api_router
from backend.app.app_host.openapi_responses import event_stream_response_docs
from backend.app.api_models import CopyJobDetailResponse, CopyJobRequest, CopyJobResponse
from backend.app.domains.copy_verify.copy_job_service import CopyJobService


def _always_continue_event_streams() -> bool:
    return True


def create_copy_verify_router(
    require_copy_job_service: Callable[[], CopyJobService],
    continue_event_streams: Callable[[], bool] = _always_continue_event_streams,
) -> APIRouter:
    router = create_api_router()

    @router.post("/api/jobs/copy-verify", response_model=CopyJobDetailResponse | list[CopyJobDetailResponse])
    def api_create_copy_verify_job(payload: CopyJobRequest, svc: CopyJobService = Depends(require_copy_job_service)) -> dict[str, Any] | list[dict[str, Any]]:
        return svc.create_job(
            source_path=payload.source_path,
            destination_path=payload.destination_path,
            source_paths=payload.source_paths,
            destination_paths=payload.destination_paths,
            algorithm=payload.algorithm,
            copy_concurrency=payload.copy_concurrency,
            verify_concurrency=payload.verify_concurrency,
        )

    @router.get("/api/jobs/copy-verify", response_model=list[CopyJobResponse])
    def api_copy_verify_jobs(svc: CopyJobService = Depends(require_copy_job_service)) -> list[dict[str, Any]]:
        return svc.list_jobs()

    @router.get(
        "/api/jobs/copy-verify/events",
        response_class=StreamingResponse,
        responses=event_stream_response_docs(),
    )
    async def api_copy_verify_job_events(svc: CopyJobService = Depends(require_copy_job_service)):
        async def stream():
            last_payload = ""
            while continue_event_streams():
                jobs = svc.list_jobs(limit=20)
                payload = f"data: {json.dumps(jobs)}\n\n"
                if payload != last_payload:
                    yield payload
                    last_payload = payload
                await asyncio.sleep(1)

        return StreamingResponse(stream(), media_type="text/event-stream")

    @router.get("/api/jobs/copy-verify/{job_id}", response_model=CopyJobDetailResponse)
    def api_copy_verify_job(job_id: str, svc: CopyJobService = Depends(require_copy_job_service)) -> dict[str, Any]:
        return svc.get_job(job_id)

    @router.post("/api/jobs/copy-verify/{job_id}/pause", response_model=CopyJobDetailResponse)
    def api_pause_copy_verify_job(job_id: str, svc: CopyJobService = Depends(require_copy_job_service)) -> dict[str, Any]:
        return svc.pause_job(job_id)

    @router.post("/api/jobs/copy-verify/{job_id}/resume", response_model=CopyJobDetailResponse)
    def api_resume_copy_verify_job(job_id: str, svc: CopyJobService = Depends(require_copy_job_service)) -> dict[str, Any]:
        return svc.resume_job(job_id)

    @router.post("/api/jobs/copy-verify/{job_id}/cancel", response_model=CopyJobDetailResponse)
    def api_cancel_copy_verify_job(job_id: str, svc: CopyJobService = Depends(require_copy_job_service)) -> dict[str, Any]:
        return svc.cancel_job(job_id)

    return router
