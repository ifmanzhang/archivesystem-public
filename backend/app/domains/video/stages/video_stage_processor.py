from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Callable

from backend.app.infrastructure.sqlite.database import connect_database, init_schema
from backend.app.core.errors import NotFoundError
from backend.app.domains.video.video_commands import VideoStageCommand
from backend.app.domains.video.video_asset_batch import (
    VideoAssetBatchPolicy,
    fail_video_job_preserving_error,
    run_video_asset_batch,
)
from backend.app.domains.video.video_dtos import VideoAssetRow, VideoStageResult
from backend.app.domains.video.video_job_lifecycle import start_video_job
from backend.app.domains.video.stages.video_stage_handlers import run_video_stage_asset_result
from backend.app.domains.video.video_gpu_resources import release_idle_embedder_gpu
from backend.app.workflow_context import VideoWorkflowContext


def process_video_stage_with_context(
    context: VideoWorkflowContext,
    command: VideoStageCommand,
    *,
    runner=None,
    shot_detector=None,
) -> VideoStageResult:
    if (
        context.resolve_video_targets is None
        or context.video_proxy_path is None
        or context.find_temp_video_proxy is None
        or context.delete_temp_video_proxies_for_asset is None
    ):
        raise ValueError("video stage context is incomplete")
    return process_video_stage(
        settings=context.settings,
        vector_store=context.vector_store,
        embedder=context.embedder,
        release_embedder=context.release_embedder,
        ensure_no_active_root_jobs=context.ensure_no_active_root_jobs,
        make_video_runner=context.make_video_runner,
        make_shot_detector=context.make_shot_detector,
        resolve_video_targets=context.resolve_video_targets,
        asset_source_path=context.asset_source_path,
        video_proxy_path=context.video_proxy_path,
        find_temp_video_proxy=context.find_temp_video_proxy,
        delete_temp_video_proxies_for_asset=context.delete_temp_video_proxies_for_asset,
        command=command,
        runner=runner,
        shot_detector=shot_detector,
    )


def process_video_stage(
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
    video_proxy_path: Callable[[str, str], Path],
    find_temp_video_proxy: Callable[[str], Path | None],
    delete_temp_video_proxies_for_asset: Callable[[str], int],
    command: VideoStageCommand,
    runner=None,
    shot_detector=None,
) -> VideoStageResult:
    normalized_stage = command.normalized_stage
    phase_by_stage = {
        "proxy": "video_proxy",
        "shot_detect": "video_shot_detect",
        "keyframes": "video_keyframe_extract",
        "embeddings": "video_embedding",
        "cleanup_proxies": "video_proxy_cleanup",
    }
    if normalized_stage not in phase_by_stage:
        raise ValueError(f"unsupported video stage: {command.stage}")
    if not command.asset_id and not command.asset_ids and not command.root_id:
        raise ValueError("root_id or asset_id is required")

    conn = connect_database(settings.db_path)
    init_schema(conn)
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
        scan_phase = phase_by_stage[normalized_stage]
        job_id = start_video_job(
            conn,
            job_id=job_id,
            root_id=target_root_id,
            phase=scan_phase,
            item_stage=scan_phase,
            assets=assets,
        )

        if normalized_stage in {"proxy", "keyframes", "cleanup_proxies"}:
            release_idle_embedder_gpu(embedder)
        video_runner = runner or make_video_runner()
        selected_shot_detector_name = (command.shot_detector or getattr(settings, "shot_detector", None) or "openclip_kts").strip().lower()
        detector = None
        if shot_detector or selected_shot_detector_name not in {"openclip_kts", "interest", "interest_kts", "content", "runner", "ffmpeg_content"}:
            detector = shot_detector or make_shot_detector(
                detector_name=selected_shot_detector_name,
                cut_threshold=command.cut_threshold,
                gradual_threshold=command.gradual_threshold,
                min_shot_frames=command.min_shot_frames,
                merge_gap_frames=command.merge_gap_frames,
            )

        def process_asset(
            asset: VideoAssetRow,
            source_path: Path | None,
            cancel_check: Callable[[], bool],
        ) -> int:
            stage_result = run_video_stage_asset_result(
                conn=conn,
                settings=settings,
                vector_store=vector_store,
                embedder=embedder,
                video_runner=video_runner,
                normalized_stage=normalized_stage,
                job_id=job_id,
                scan_phase=scan_phase,
                asset=asset,
                source_path=source_path,
                command=command,
                video_proxy_path=video_proxy_path,
                find_temp_video_proxy=find_temp_video_proxy,
                delete_temp_video_proxies_for_asset=delete_temp_video_proxies_for_asset,
                shot_detector=detector,
                shot_detector_name=selected_shot_detector_name,
                cancel_check=cancel_check,
            )
            return int(stage_result.get("updated_assets") or 0)

        return run_video_asset_batch(
            conn,
            job_id=job_id,
            assets=assets,
            root_path=root_path,
            asset_source_path=asset_source_path,
            action=process_asset,
            policy=VideoAssetBatchPolicy(
                phase=scan_phase,
                item_stage=scan_phase,
                running_phase=scan_phase,
                final_phase=scan_phase,
                asset_loop_boundary=f"video_stage:{normalized_stage}",
                proxy_boundary=f"video_stage:{normalized_stage}:proxy_runner",
                final_boundary=f"video_stage:{normalized_stage}:final",
                diagnostic_stage=normalized_stage,
                diagnostic_profile="stage",
                source_required=normalized_stage != "cleanup_proxies",
                mark_asset_indexed_on_success=True,
            ),
        )
    except Exception as exc:
        fail_video_job_preserving_error(conn, job_id=job_id, error=exc)
        raise
    finally:
        if "job_id" in locals() and job_id:
            shutil.rmtree(settings.temp_dir / "video_interest" / str(job_id), ignore_errors=True)
        if normalized_stage == "embeddings":
            release_embedder()
        conn.close()
