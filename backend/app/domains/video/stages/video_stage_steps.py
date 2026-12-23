from __future__ import annotations

from pathlib import Path
from typing import Callable

from backend.app.domains.video.video import (
    detect_video_interest_segments,
    detect_video_shots,
    embed_video_keyframes,
    extract_video_keyframes,
    load_video_keyframes,
    load_video_segments,
    prepare_video_metadata,
    record_proxy_diagnostics,
    render_video_proxy,
)
from backend.app.domains.video.video_dtos import VideoAssetRow
from backend.app.domains.video.video_job_progress import make_video_progress_callback
from backend.app.domains.video.video_proxy_artifacts import (
    delete_video_proxy_artifact,
    resolve_existing_video_proxy,
    upsert_video_proxy_artifact,
    video_proxy_artifact_path,
)
from backend.app.domains.video.video_proxy_cancel import VideoProxyCancelCheck


def run_proxy_stage(
    *,
    conn,
    settings,
    video_runner,
    job_id: str,
    scan_phase: str,
    asset: VideoAssetRow,
    source_path: Path,
    force: bool,
    find_temp_video_proxy: Callable[[str], Path | None],
    delete_temp_video_proxies_for_asset: Callable[[str], int],
    cancel_check: VideoProxyCancelCheck = None,
) -> int:
    if force:
        delete_temp_video_proxies_for_asset(asset["asset_id"])
        delete_video_proxy_artifact(conn, derived_dir=settings.derived_dir, asset_id=asset["asset_id"])
    else:
        existing_proxy = resolve_existing_video_proxy(
            conn,
            derived_dir=settings.derived_dir,
            asset_id=asset["asset_id"],
            find_temp_proxy=find_temp_video_proxy,
        )
        if existing_proxy is not None:
            existing_proxy_path = existing_proxy["path"]
            if not existing_proxy.get("registered", True) and existing_proxy_path.is_relative_to(settings.derived_dir):
                upsert_video_proxy_artifact(
                    conn,
                    asset_id=asset["asset_id"],
                    relative_path=existing_proxy_path.relative_to(settings.derived_dir).as_posix(),
                    size_bytes=existing_proxy_path.stat().st_size,
                    generation_method=existing_proxy["proxy_action"],
                )
            record_proxy_diagnostics(
                conn,
                asset["asset_id"],
                {
                    "profile": existing_proxy["proxy_action"],
                    "proxy_action": existing_proxy["proxy_action"],
                    "decode": "cached",
                    "lut": "cached",
                    "scale": "cached",
                    "encode": "cached",
                    "gpu_lut": False,
                    "output": "",
                    "fallback_errors": "",
                },
            )
            return 0
    proxy_path = video_proxy_artifact_path(settings.derived_dir, asset["asset_id"])
    _metadata, lut = prepare_video_metadata(
        conn,
        asset=asset,
        source_path=source_path,
        runner=video_runner,
        lut_dir=settings.video_lut_dir,
        exiftool_path=settings.exiftool_path,
    )
    proxy_diagnostics = render_video_proxy(
        asset=asset,
        source_path=source_path,
        proxy_path=proxy_path,
        runner=video_runner,
        lut=lut,
        proxy_height=settings.video_proxy_height,
        cpu_fallback=settings.video_cpu_fallback,
        force=force,
        progress_callback=make_video_progress_callback(
            conn,
            job_id=job_id,
            stage=scan_phase,
            asset_id=asset["asset_id"],
        ),
        cancel_check=cancel_check,
    )
    proxy_diagnostics["proxy_action"] = str(proxy_diagnostics.get("proxy_action") or "rendered")
    record_proxy_diagnostics(conn, asset["asset_id"], proxy_diagnostics)
    upsert_video_proxy_artifact(
        conn,
        asset_id=asset["asset_id"],
        relative_path=proxy_path.relative_to(settings.derived_dir).as_posix(),
        size_bytes=proxy_path.stat().st_size,
        generation_method=str(proxy_diagnostics.get("profile") or "video_proxy"),
    )
    return 1


def run_shot_detect_stage(
    *,
    conn,
    settings,
    embedder,
    video_runner,
    job_id: str,
    scan_phase: str,
    asset: VideoAssetRow,
    source_path: Path,
    video_proxy_path: Callable[[str, str], Path],
    find_temp_video_proxy: Callable[[str], Path | None],
    sample_interval_seconds: float | None,
    min_segment_seconds: float | None,
    target_segment_seconds: float | None,
    max_segment_seconds: float | None,
    keyframes_per_segment: int | None,
    shot_detector=None,
    shot_detector_name: str | None = None,
    cancel_check: VideoProxyCancelCheck = None,
) -> int:
    resolved_proxy = resolve_existing_video_proxy(
        conn,
        derived_dir=settings.derived_dir,
        asset_id=asset["asset_id"],
        find_temp_proxy=find_temp_video_proxy,
    )
    proxy_path = resolved_proxy["path"] if resolved_proxy is not None else None
    metadata, lut = prepare_video_metadata(
        conn,
        asset=asset,
        source_path=source_path,
        runner=video_runner,
        lut_dir=settings.video_lut_dir,
        exiftool_path=settings.exiftool_path,
    )
    if proxy_path is None:
        proxy_path = video_proxy_path(job_id, asset["asset_id"])
        proxy_diagnostics = render_video_proxy(
            asset=asset,
            source_path=source_path,
            proxy_path=proxy_path,
            runner=video_runner,
            lut=lut,
            proxy_height=settings.video_proxy_height,
            cpu_fallback=settings.video_cpu_fallback,
            force=True,
            progress_callback=make_video_progress_callback(
                conn,
                job_id=job_id,
                stage=scan_phase,
                asset_id=asset["asset_id"],
                progress_stage="video_proxy_for_interest",
            ),
            cancel_check=cancel_check,
        )
        proxy_diagnostics["proxy_action"] = str(proxy_diagnostics.get("proxy_action") or "rendered_temp_for_shot_detect")
        record_proxy_diagnostics(conn, asset["asset_id"], proxy_diagnostics)
    if uses_interest_segments(shot_detector_name) and shot_detector is None:
        shots = detect_video_interest_segments(
            conn,
            asset=asset,
            source_path=proxy_path,
            metadata=metadata,
            runner=video_runner,
            embedder=embedder,
            temp_dir=settings.temp_dir / "video_interest" / job_id,
            sample_interval_seconds=settings.video_interest_sample_interval_seconds if sample_interval_seconds is None else sample_interval_seconds,
            min_segment_seconds=settings.video_interest_min_segment_seconds if min_segment_seconds is None else min_segment_seconds,
            target_segment_seconds=settings.video_interest_target_segment_seconds if target_segment_seconds is None else target_segment_seconds,
            max_segment_seconds=settings.video_interest_max_segment_seconds if max_segment_seconds is None else max_segment_seconds,
            keyframes_per_segment=settings.video_interest_keyframes_per_segment if keyframes_per_segment is None else keyframes_per_segment,
        )
    else:
        shots = detect_video_shots(
            conn,
            asset=asset,
            source_path=proxy_path,
            metadata=metadata,
            runner=video_runner,
            shot_detector=shot_detector,
        )
    return len(shots)


def uses_interest_segments(shot_detector_name: str | None) -> bool:
    return (shot_detector_name or "openclip_kts").strip().lower() in {"openclip_kts", "interest", "interest_kts"}


def run_keyframe_stage(
    *,
    conn,
    settings,
    video_runner,
    asset: VideoAssetRow,
    source_path: Path,
    force: bool,
) -> int:
    _metadata, lut = prepare_video_metadata(
        conn,
        asset=asset,
        source_path=source_path,
        runner=video_runner,
        lut_dir=settings.video_lut_dir,
        exiftool_path=settings.exiftool_path,
    )
    shots = load_video_segments(conn, asset["asset_id"])
    keyframes = extract_video_keyframes(
        conn,
        asset=asset,
        source_path=source_path,
        derived_dir=settings.derived_dir,
        runner=video_runner,
        shots=shots,
        lut=lut,
        force=force,
    )
    return len(keyframes)


def run_embedding_stage(
    *,
    conn,
    settings,
    vector_store,
    embedder,
    asset: VideoAssetRow,
) -> int:
    keyframes = load_video_keyframes(conn, asset=asset, derived_dir=settings.derived_dir)
    updated = embed_video_keyframes(
        conn,
        asset=asset,
        derived_dir=settings.derived_dir,
        vector_store=vector_store,
        embedder=embedder,
        qdrant_collection=settings.qdrant_collection,
        vector_dim=settings.embedding_dim,
        keyframes=keyframes,
    )
    conn.execute(
        "UPDATE assets SET scan_status='indexed', scan_error=NULL, updated_at=CURRENT_TIMESTAMP WHERE asset_id=?",
        (asset["asset_id"],),
    )
    return updated
