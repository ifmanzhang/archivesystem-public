from __future__ import annotations

from typing import Any, Callable

from backend.app.core.background_work import schedule_background_work
from backend.app.import_service import ImportService
from backend.app.domains.jobs.job_service import JobService
from backend.app.domains.video.video_commands import VideoProcessCommand, VideoStageCommand
from backend.app.domains.video.video_workflow_service import VideoWorkflowService

RunDetached = Callable[[str, Callable[[], None]], None]


def _mark_failed(jobs: JobService, job_id: str, error: Exception) -> None:
    jobs.mark_failed(job_id, error)


def queue_scan_job(payload: Any, jobs: JobService, imports: ImportService, run_detached: RunDetached) -> dict[str, Any]:
    job = jobs.create_processing_job(
        payload.root_id,
        job_type="scan",
        phase="planning",
        scope={"root_id": payload.root_id},
        options={"include_jpegs": payload.include_jpegs, "extract_metadata": False},
    )

    def run_scan() -> None:
        try:
            imports.scan_root(
                payload.root_id,
                job_id=job["job_id"],
                extract_metadata=False,
                include_jpegs=payload.include_jpegs,
            )
        except Exception as exc:
            _mark_failed(jobs, job["job_id"], exc)
            raise

    schedule_background_work(
        run_detached,
        "scan",
        run_scan,
        on_schedule_error=lambda exc: jobs.mark_failed(job["job_id"], exc),
    )
    return {"queued": True, "root_id": payload.root_id, "job_id": job["job_id"]}


def queue_metadata_backfill(payload: Any, jobs: JobService, imports: ImportService, run_detached: RunDetached) -> dict[str, Any]:
    target_folder_path = str(payload.folder_path or "")
    job, created = jobs.create_or_reuse_processing_job(
        payload.root_id,
        job_type="metadata",
        phase="metadata_extracting",
        target_folder_path=target_folder_path,
        scope={"root_id": payload.root_id, "folder_path": target_folder_path},
        options={"limit": payload.limit, "folder_path": payload.folder_path},
    )
    if not created:
        return {"queued": True, "root_id": payload.root_id, "job_id": job["job_id"]}

    def run_backfill() -> None:
        try:
            imports.backfill_metadata(
                payload.root_id,
                payload.limit,
                folder_path=payload.folder_path,
                job_id=job["job_id"],
            )
        except Exception as exc:
            _mark_failed(jobs, job["job_id"], exc)
            raise

    schedule_background_work(
        run_detached,
        "metadata-backfill",
        run_backfill,
        on_schedule_error=lambda exc: jobs.mark_failed(job["job_id"], exc),
    )
    return {"queued": True, "root_id": payload.root_id, "job_id": job["job_id"]}


def queue_thumbnail_backfill(payload: Any, jobs: JobService, imports: ImportService, run_detached: RunDetached) -> dict[str, Any]:
    target_folder_path = str(payload.folder_path or "")
    job, created = jobs.create_or_reuse_processing_job(
        payload.root_id,
        job_type="thumbnail",
        phase="planning",
        target_folder_path=target_folder_path,
        scope={"root_id": payload.root_id, "folder_path": target_folder_path},
        options={
            "limit": payload.limit,
            "force": payload.force,
            "folder_path": payload.folder_path,
            "priority_asset_ids": list(payload.priority_asset_ids or []),
        },
    )
    if not created:
        return {"queued": True, "root_id": payload.root_id, "job_id": job["job_id"]}

    def run_backfill() -> None:
        try:
            imports.backfill_thumbnails(
                payload.root_id,
                payload.limit,
                force=payload.force,
                folder_path=payload.folder_path,
                priority_asset_ids=payload.priority_asset_ids,
                job_id=job["job_id"],
            )
        except Exception as exc:
            _mark_failed(jobs, job["job_id"], exc)
            raise

    schedule_background_work(
        run_detached,
        "thumbnail-backfill",
        run_backfill,
        on_schedule_error=lambda exc: jobs.mark_failed(job["job_id"], exc),
    )
    return {"queued": True, "root_id": payload.root_id, "job_id": job["job_id"]}


def queue_embedding_backfill(payload: Any, jobs: JobService, imports: ImportService, run_detached: RunDetached) -> dict[str, Any]:
    target_folder_path = str(payload.folder_path or "")
    job, created = jobs.create_or_reuse_processing_job(
        payload.root_id,
        job_type="embedding",
        phase="planning",
        target_folder_path=target_folder_path,
        scope={"root_id": payload.root_id, "folder_path": target_folder_path},
        options={
            "limit": payload.limit,
            "folder_path": payload.folder_path,
            "priority_asset_ids": list(payload.priority_asset_ids or []),
        },
    )
    if not created:
        return {"queued": True, "root_id": payload.root_id, "job_id": job["job_id"]}

    def run_backfill() -> None:
        try:
            imports.backfill_embeddings(
                payload.root_id,
                payload.limit,
                folder_path=payload.folder_path,
                priority_asset_ids=payload.priority_asset_ids,
                job_id=job["job_id"],
            )
        except Exception as exc:
            _mark_failed(jobs, job["job_id"], exc)
            raise

    schedule_background_work(
        run_detached,
        "embedding-backfill",
        run_backfill,
        on_schedule_error=lambda exc: jobs.mark_failed(job["job_id"], exc),
    )
    return {"queued": True, "root_id": payload.root_id, "job_id": job["job_id"]}


def queue_video_process(
    command: VideoProcessCommand,
    jobs: JobService,
    videos: VideoWorkflowService,
    run_detached: RunDetached,
) -> dict[str, Any]:
    job = jobs.create_video_job(
        root_id=command.root_id,
        asset_id=command.asset_id,
        phase="video_metadata",
        scope={"root_id": command.root_id, "folder_path": command.folder_path, "asset_id": command.asset_id},
        options=command.job_options(),
    )

    def run_video_process() -> None:
        try:
            videos.process_videos(command.with_job_id(job["job_id"]))
        except Exception as exc:
            _mark_failed(jobs, job["job_id"], exc)
            raise

    schedule_background_work(
        run_detached,
        "video-process",
        run_video_process,
        on_schedule_error=lambda exc: jobs.mark_failed(job["job_id"], exc),
    )
    return {"queued": True, "root_id": command.root_id, "asset_id": command.asset_id, "job_id": job["job_id"]}


def queue_video_stage(
    command: VideoStageCommand,
    jobs: JobService,
    videos: VideoWorkflowService,
    run_detached: RunDetached,
) -> dict[str, Any]:
    phase_by_stage = {
        "proxy": "video_proxy",
        "shot_detect": "video_shot_detect",
        "keyframes": "video_keyframe_extract",
        "embeddings": "video_embedding",
        "cleanup_proxies": "video_proxy_cleanup",
    }
    stage = command.stage
    job = jobs.create_video_job(
        root_id=command.root_id,
        asset_id=command.asset_id,
        phase=phase_by_stage.get(stage, "video"),
        scope={"root_id": command.root_id, "folder_path": command.folder_path, "asset_id": command.asset_id},
        options=command.job_options(),
    )

    def run_video_stage() -> None:
        try:
            videos.process_video_stage(command.with_job_id(job["job_id"]))
        except Exception as exc:
            _mark_failed(jobs, job["job_id"], exc)
            raise

    schedule_background_work(
        run_detached,
        f"video-{stage}",
        run_video_stage,
        on_schedule_error=lambda exc: jobs.mark_failed(job["job_id"], exc),
    )
    return {
        "queued": True,
        "stage": stage,
        "root_id": command.root_id,
        "asset_id": command.asset_id,
        "job_id": job["job_id"],
    }
