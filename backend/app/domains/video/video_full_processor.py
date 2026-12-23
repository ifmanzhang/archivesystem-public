from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Callable

from backend.app.infrastructure.sqlite.database import connect_database, init_schema
from backend.app.core.errors import NotFoundError
from backend.app.domains.video.video_commands import VideoProcessCommand
from backend.app.domains.video.video_asset_batch import (
    VideoAssetBatchPolicy,
    fail_video_job_preserving_error,
    run_video_asset_batch,
)
from backend.app.domains.video.video_dtos import VideoAssetRow, VideoStageResult
from backend.app.domains.video.video import process_video_asset
from backend.app.domains.video.video_gpu_resources import release_idle_embedder_gpu
from backend.app.domains.video.video_job_lifecycle import start_video_job
from backend.app.domains.video.video_job_progress import make_video_progress_callback
from backend.app.workflow_context import VideoWorkflowContext


def process_videos_with_context(
    context: VideoWorkflowContext,
    command: VideoProcessCommand,
    *,
    runner=None,
) -> VideoStageResult:
    return process_videos(
        settings=context.settings,
        vector_store=context.vector_store,
        embedder=context.embedder,
        release_embedder=context.release_embedder,
        ensure_no_active_root_jobs=context.ensure_no_active_root_jobs,
        make_video_runner=context.make_video_runner,
        make_shot_detector=context.make_shot_detector,
        resolve_video_targets=context.resolve_video_targets,
        asset_source_path=context.asset_source_path,
        command=command,
        runner=runner,
    )


def process_videos(
    *,
    settings,
    vector_store,
    embedder,
    release_embedder: Callable[[], None],
    ensure_no_active_root_jobs: Callable[..., None],
    make_video_runner: Callable[[], Any],
    make_shot_detector: Callable[..., Any],
    resolve_video_targets: Callable[..., tuple[str, Any, list[VideoAssetRow]]],
    asset_source_path: Callable[[Path, VideoAssetRow], Path],
    command: VideoProcessCommand,
    runner=None,
) -> VideoStageResult:
    conn = connect_database(settings.db_path)
    init_schema(conn)
    temp_proxy_dir: Path | None = None
    release_embedder_on_exit = False
    job_id = command.job_id
    try:
        target_root_id, root, assets = resolve_video_targets(
            conn,
            root_id=command.root_id,
            folder_path=command.folder_path,
            asset_id=command.asset_id,
            asset_ids=command.target_asset_ids(),
            limit=command.limit,
        )
        ensure_no_active_root_jobs(target_root_id, exclude_job_id=job_id)
        root_path = Path(root["root_path"]).resolve()
        if not root_path.exists():
            raise NotFoundError("root path is offline")
        job_id = start_video_job(
            conn,
            job_id=job_id,
            root_id=target_root_id,
            phase="video_metadata",
            item_stage="video_process",
            assets=assets,
        )
        selected_shot_detector_name = (command.shot_detector or getattr(settings, "shot_detector", None) or "openclip_kts").strip().lower()
        shot_detector_instance = None
        if selected_shot_detector_name not in {
            "openclip_kts",
            "interest",
            "interest_kts",
            "content",
            "runner",
            "ffmpeg_content",
        }:
            shot_detector_instance = make_shot_detector(
                detector_name=selected_shot_detector_name,
                cut_threshold=command.cut_threshold,
                gradual_threshold=command.gradual_threshold,
                min_shot_frames=command.min_shot_frames,
                merge_gap_frames=command.merge_gap_frames,
            )
        release_idle_embedder_gpu(embedder)
        release_embedder_on_exit = True
        video_runner = runner or make_video_runner()
        temp_proxy_dir = settings.temp_dir / "video_proxies" / job_id

        def process_asset(
            asset: VideoAssetRow,
            source_path: Path | None,
            cancel_check: Callable[[], bool],
        ) -> int:
            if source_path is None:
                raise ValueError("full video processing requires a source path")
            result = process_video_asset(
                conn,
                asset=asset,
                source_path=source_path,
                derived_dir=settings.derived_dir,
                temp_proxy_dir=temp_proxy_dir,
                vector_store=vector_store,
                embedder=embedder,
                qdrant_collection=settings.qdrant_collection,
                vector_dim=settings.embedding_dim,
                lut_dir=settings.video_lut_dir,
                proxy_height=settings.video_proxy_height,
                cpu_fallback=settings.video_cpu_fallback,
                runner=video_runner,
                shot_detector=shot_detector_instance,
                shot_detector_name=selected_shot_detector_name,
                sample_interval_seconds=(
                    settings.video_interest_sample_interval_seconds if command.sample_interval_seconds is None else command.sample_interval_seconds
                ),
                min_segment_seconds=(settings.video_interest_min_segment_seconds if command.min_segment_seconds is None else command.min_segment_seconds),
                target_segment_seconds=(
                    settings.video_interest_target_segment_seconds if command.target_segment_seconds is None else command.target_segment_seconds
                ),
                max_segment_seconds=(settings.video_interest_max_segment_seconds if command.max_segment_seconds is None else command.max_segment_seconds),
                keyframes_per_segment=(
                    settings.video_interest_keyframes_per_segment if command.keyframes_per_segment is None else command.keyframes_per_segment
                ),
                exiftool_path=settings.exiftool_path,
                progress_callback=make_video_progress_callback(
                    conn,
                    job_id=job_id,
                    stage="video_process",
                    asset_id=asset["asset_id"],
                ),
                cancel_check=cancel_check,
                force=command.force,
            )
            return int(result.get("keyframes") or 0)

        return run_video_asset_batch(
            conn,
            job_id=job_id,
            assets=assets,
            root_path=root_path,
            asset_source_path=asset_source_path,
            action=process_asset,
            policy=VideoAssetBatchPolicy(
                phase="video_process",
                item_stage="video_process",
                running_phase="proxy_rendering",
                final_phase="completed",
                asset_loop_boundary="video_full:asset_loop",
                proxy_boundary="video_full:proxy_runner",
                final_boundary="video_full:final",
                diagnostic_stage="video_process",
                diagnostic_profile="full",
            ),
        )
    except Exception as exc:
        fail_video_job_preserving_error(conn, job_id=job_id, error=exc)
        raise
    finally:
        if temp_proxy_dir is not None:
            shutil.rmtree(temp_proxy_dir, ignore_errors=True)
        if release_embedder_on_exit:
            release_embedder()
        if "job_id" in locals() and job_id:
            shutil.rmtree(settings.temp_dir / "video_interest" / str(job_id), ignore_errors=True)
        conn.close()
