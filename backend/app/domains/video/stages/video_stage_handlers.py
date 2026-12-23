from __future__ import annotations

from pathlib import Path
from typing import Callable

from backend.app.domains.video.video_commands import VideoStageCommand
from backend.app.domains.video.video_dtos import VideoAssetRow, VideoStageHandlerResult, video_stage_handler_result, video_workflow_diagnostic
from backend.app.domains.video.video_proxy_artifacts import delete_video_proxy_artifact
from backend.app.domains.video.video_proxy_cancel import VideoProxyCancelCheck
from backend.app.domains.video.stages.video_stage_steps import (
    run_embedding_stage,
    run_keyframe_stage,
    run_proxy_stage,
    run_shot_detect_stage,
)


def run_video_stage_asset(
    *,
    conn,
    settings,
    vector_store,
    embedder,
    video_runner,
    normalized_stage: str,
    job_id: str,
    scan_phase: str,
    asset: VideoAssetRow,
    source_path: Path | None,
    command: VideoStageCommand,
    video_proxy_path: Callable[[str, str], Path],
    find_temp_video_proxy: Callable[[str], Path | None],
    delete_temp_video_proxies_for_asset: Callable[[str], int],
    shot_detector=None,
    shot_detector_name: str | None = None,
    cancel_check: VideoProxyCancelCheck = None,
) -> int:
    if normalized_stage == "cleanup_proxies":
        removed = delete_temp_video_proxies_for_asset(asset["asset_id"])
        derived_dir = getattr(settings, "derived_dir", None)
        if derived_dir is not None:
            removed += delete_video_proxy_artifact(
                conn,
                derived_dir=derived_dir,
                asset_id=asset["asset_id"],
            )
        return removed
    if source_path is None:
        raise ValueError(f"source_path is required for video stage: {normalized_stage}")
    if normalized_stage == "proxy":
        return run_proxy_stage(
            conn=conn,
            settings=settings,
            video_runner=video_runner,
            job_id=job_id,
            scan_phase=scan_phase,
            asset=asset,
            source_path=source_path,
            force=command.force,
            find_temp_video_proxy=find_temp_video_proxy,
            delete_temp_video_proxies_for_asset=delete_temp_video_proxies_for_asset,
            cancel_check=cancel_check,
        )
    if normalized_stage == "shot_detect":
        return run_shot_detect_stage(
            conn=conn,
            settings=settings,
            embedder=embedder,
            video_runner=video_runner,
            job_id=job_id,
            scan_phase=scan_phase,
            asset=asset,
            source_path=source_path,
            video_proxy_path=video_proxy_path,
            find_temp_video_proxy=find_temp_video_proxy,
            sample_interval_seconds=command.sample_interval_seconds,
            min_segment_seconds=command.min_segment_seconds,
            target_segment_seconds=command.target_segment_seconds,
            max_segment_seconds=command.max_segment_seconds,
            keyframes_per_segment=command.keyframes_per_segment,
            shot_detector=shot_detector,
            shot_detector_name=shot_detector_name,
            cancel_check=cancel_check,
        )
    if normalized_stage == "keyframes":
        return run_keyframe_stage(
            conn=conn,
            settings=settings,
            video_runner=video_runner,
            asset=asset,
            source_path=source_path,
            force=command.force,
        )
    if normalized_stage == "embeddings":
        return run_embedding_stage(
            conn=conn,
            settings=settings,
            vector_store=vector_store,
            embedder=embedder,
            asset=asset,
        )
    raise ValueError(f"unsupported video stage: {normalized_stage}")


def run_video_stage_asset_result(
    *,
    conn,
    settings,
    vector_store,
    embedder,
    video_runner,
    normalized_stage: str,
    job_id: str,
    scan_phase: str,
    asset: VideoAssetRow,
    source_path: Path | None,
    command: VideoStageCommand,
    video_proxy_path: Callable[[str, str], Path],
    find_temp_video_proxy: Callable[[str], Path | None],
    delete_temp_video_proxies_for_asset: Callable[[str], int],
    shot_detector=None,
    shot_detector_name: str | None = None,
    cancel_check: VideoProxyCancelCheck = None,
) -> VideoStageHandlerResult:
    updated = run_video_stage_asset(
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
        shot_detector=shot_detector,
        shot_detector_name=shot_detector_name,
        cancel_check=cancel_check,
    )
    return video_stage_handler_result(
        stage=normalized_stage,
        asset_id=asset["asset_id"],
        updated_assets=updated,
        diagnostic=video_workflow_diagnostic(
            normalized_stage,
            "completed",
            result={"updated_assets": updated, "scan_phase": scan_phase},
        ),
    )
