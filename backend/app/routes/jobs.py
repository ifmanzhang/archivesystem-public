from __future__ import annotations

import asyncio
import json
from typing import Any, Callable

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from backend.app.app_host.error_handlers import create_api_router
from backend.app.app_host.openapi_responses import event_stream_response_docs
from ..api_models import (
    CanonicalJobResponse,
    EmbeddingBackfillRequest,
    EmbeddingVerifyRequest,
    EmbeddingVerifyResponse,
    MetadataBackfillRequest,
    QueuedJobResponse,
    ScanRequest,
    ThumbnailBackfillRequest,
    VideoProcessRequest,
)
from ..import_service import ImportService
from backend.app.domains.jobs.job_queue_service import (
    queue_embedding_backfill,
    queue_metadata_backfill,
    queue_scan_job,
    queue_thumbnail_backfill,
    queue_video_process,
    queue_video_stage,
)
from backend.app.domains.jobs.job_service import JobService
from backend.app.domains.jobs.runtime.status import INTERACTIVE_JOB_KINDS
from backend.app.domains.video.video_commands import VideoProcessCommand, VideoStageCommand
from ..maintenance_service import MaintenanceService
from backend.app.routes.job_runtime_routes import include_job_runtime_routes
from backend.app.domains.video.video_workflow_service import VideoWorkflowService


def _always_continue_event_streams() -> bool:
    return True


JOB_EVENT_SNAPSHOT_LIMIT = 200


def create_jobs_router(
    require_job_service: Callable[[], JobService],
    require_import_service: Callable[[], ImportService],
    require_video_service: Callable[[], VideoWorkflowService],
    require_maintenance_service: Callable[[], MaintenanceService],
    run_detached: Callable[[str, Callable[[], None]], None],
    require_copy_job_service: Callable[[], Any] | None = None,
    continue_event_streams: Callable[[], bool] = _always_continue_event_streams,
) -> APIRouter:
    router = create_api_router()

    @router.post("/api/scans", response_model=QueuedJobResponse)
    def api_scan(
        payload: ScanRequest,
        jobs: JobService = Depends(require_job_service),
        imports: ImportService = Depends(require_import_service),
    ):
        return queue_scan_job(payload, jobs, imports, run_detached)

    @router.post("/api/metadata/backfill", response_model=QueuedJobResponse)
    def api_backfill_metadata(
        payload: MetadataBackfillRequest,
        jobs: JobService = Depends(require_job_service),
        imports: ImportService = Depends(require_import_service),
    ):
        return queue_metadata_backfill(payload, jobs, imports, run_detached)

    @router.post("/api/thumbnails/backfill", response_model=QueuedJobResponse)
    def api_backfill_thumbnails(
        payload: ThumbnailBackfillRequest,
        jobs: JobService = Depends(require_job_service),
        imports: ImportService = Depends(require_import_service),
    ):
        return queue_thumbnail_backfill(payload, jobs, imports, run_detached)

    @router.post("/api/index/backfill", response_model=QueuedJobResponse)
    def api_backfill_embeddings(
        payload: EmbeddingBackfillRequest,
        jobs: JobService = Depends(require_job_service),
        imports: ImportService = Depends(require_import_service),
    ):
        return queue_embedding_backfill(payload, jobs, imports, run_detached)

    @router.post("/api/index/verify", response_model=EmbeddingVerifyResponse)
    def api_verify_embeddings(
        payload: EmbeddingVerifyRequest,
        svc: MaintenanceService = Depends(require_maintenance_service),
    ) -> dict[str, Any]:
        return svc.verify_embedding_status(root_id=payload.root_id, folder_path=payload.folder_path, limit=payload.limit)

    @router.post("/api/videos/process", response_model=QueuedJobResponse)
    def api_process_videos(
        payload: VideoProcessRequest,
        jobs: JobService = Depends(require_job_service),
        videos: VideoWorkflowService = Depends(require_video_service),
    ) -> dict[str, Any]:
        return queue_video_process(VideoProcessCommand.from_request(payload), jobs, videos, run_detached)

    @router.post("/api/videos/proxy", response_model=QueuedJobResponse)
    def api_video_stage_proxy(
        payload: VideoProcessRequest,
        jobs: JobService = Depends(require_job_service),
        videos: VideoWorkflowService = Depends(require_video_service),
    ) -> dict[str, Any]:
        return queue_video_stage(VideoStageCommand.from_request("proxy", payload), jobs, videos, run_detached)

    @router.post("/api/videos/shot-detect", response_model=QueuedJobResponse)
    def api_video_stage_shot_detect(
        payload: VideoProcessRequest,
        jobs: JobService = Depends(require_job_service),
        videos: VideoWorkflowService = Depends(require_video_service),
    ) -> dict[str, Any]:
        return queue_video_stage(VideoStageCommand.from_request("shot_detect", payload), jobs, videos, run_detached)

    @router.post("/api/videos/keyframes", response_model=QueuedJobResponse)
    def api_video_stage_keyframes(
        payload: VideoProcessRequest,
        jobs: JobService = Depends(require_job_service),
        videos: VideoWorkflowService = Depends(require_video_service),
    ) -> dict[str, Any]:
        return queue_video_stage(VideoStageCommand.from_request("keyframes", payload), jobs, videos, run_detached)

    @router.post("/api/videos/embeddings", response_model=QueuedJobResponse)
    def api_video_stage_embeddings(
        payload: VideoProcessRequest,
        jobs: JobService = Depends(require_job_service),
        videos: VideoWorkflowService = Depends(require_video_service),
    ) -> dict[str, Any]:
        return queue_video_stage(VideoStageCommand.from_request("embeddings", payload), jobs, videos, run_detached)

    @router.post("/api/videos/cleanup-proxies", response_model=QueuedJobResponse)
    def api_video_stage_cleanup_proxies(
        payload: VideoProcessRequest,
        jobs: JobService = Depends(require_job_service),
        videos: VideoWorkflowService = Depends(require_video_service),
    ) -> dict[str, Any]:
        return queue_video_stage(VideoStageCommand.from_request("cleanup_proxies", payload), jobs, videos, run_detached)

    @router.get("/api/jobs", response_model=list[CanonicalJobResponse])
    def api_jobs(
        limit: int = 50,
        status: str | None = None,
        job_kind: str | None = None,
        root_id: str | None = None,
        svc: JobService = Depends(require_job_service),
    ) -> list[dict[str, Any]]:
        return svc.list_runtime_jobs(limit=limit, status=status, job_kind=job_kind, root_id=root_id)

    @router.post("/api/jobs/{job_id}/cancel", response_model=CanonicalJobResponse)
    def api_cancel_job(job_id: str, svc: JobService = Depends(require_job_service)) -> dict[str, Any]:
        job = svc.get_runtime_job(job_id)
        _ensure_interactive_control(job)
        if job["job_kind"] == "copy_verify" and require_copy_job_service is not None:
            require_copy_job_service().cancel_job(job_id)
            return svc.get_runtime_job(job_id)
        return svc.cancel_job(job_id)

    @router.post("/api/jobs/{job_id}/pause", response_model=CanonicalJobResponse)
    def api_pause_job(job_id: str, svc: JobService = Depends(require_job_service)) -> dict[str, Any]:
        job = svc.get_runtime_job(job_id)
        _ensure_interactive_control(job)
        if job["job_kind"] == "copy_verify" and require_copy_job_service is not None:
            require_copy_job_service().pause_job(job_id)
            return svc.get_runtime_job(job_id)
        return svc.pause_job(job_id)

    @router.post("/api/jobs/{job_id}/resume", response_model=CanonicalJobResponse)
    def api_resume_job(job_id: str, svc: JobService = Depends(require_job_service)) -> dict[str, Any]:
        job = svc.get_runtime_job(job_id)
        _ensure_interactive_control(job)
        if job["job_kind"] == "copy_verify" and require_copy_job_service is not None:
            require_copy_job_service().resume_job(job_id)
            return svc.get_runtime_job(job_id)
        return svc.resume_job(job_id)

    @router.get(
        "/api/jobs/events",
        response_class=StreamingResponse,
        responses=event_stream_response_docs(),
    )
    async def api_job_events(svc: JobService = Depends(require_job_service)):
        async def stream():
            last_payload = ""
            heartbeat = 0
            while continue_event_streams():
                jobs = svc.list_runtime_jobs(limit=JOB_EVENT_SNAPSHOT_LIMIT)
                payload = json.dumps(jobs)
                if payload != last_payload:
                    yield f"event: jobs\ndata: {payload}\n\n"
                    last_payload = payload
                    heartbeat = 0
                else:
                    heartbeat += 1
                    if heartbeat >= 20:
                        yield ": heartbeat\n\n"
                        heartbeat = 0
                await asyncio.sleep(0.5)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    include_job_runtime_routes(
        router,
        require_job_service,
        require_copy_job_service,
        require_import_service,
        require_video_service,
        run_detached,
    )

    return router


def _ensure_interactive_control(job: dict[str, Any]) -> None:
    if job["job_kind"] not in INTERACTIVE_JOB_KINDS:
        raise ValueError(f"interactive control is not supported for job kind {job['job_kind']}")
