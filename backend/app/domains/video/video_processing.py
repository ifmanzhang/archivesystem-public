from __future__ import annotations

from pathlib import Path
from typing import Callable

from backend.app.infrastructure.vector_store import InMemoryVectorStore, QdrantVectorStore
from backend.app.domains.video.video_dtos import VideoAssetRow, VideoProcessResult, VideoStageProgressEvent
from backend.app.domains.video.video_embeddings import embed_video_keyframes
from backend.app.domains.video.segments.video_interest import detect_video_interest_segments
from backend.app.domains.video.segments.video_segment_queries import detect_video_shots
from backend.app.domains.video.keyframes.video_keyframes import extract_video_keyframes
from backend.app.domains.video.proxy.video_metadata_proxy import prepare_video_metadata, record_proxy_diagnostics, render_video_proxy
from backend.app.domains.video.video_models import ShotDetector, VideoRunner
from backend.app.domains.video.video_proxy_artifacts import (
    delete_video_proxy_artifact,
    resolve_existing_video_proxy,
    upsert_video_proxy_artifact,
    video_proxy_artifact_path,
)
from backend.app.domains.video.video_proxy_cancel import VideoProxyCancelCheck



def process_video_asset(
    conn,
    *,
    asset: VideoAssetRow,
    source_path: Path,
    derived_dir: Path,
    temp_proxy_dir: Path,
    vector_store: InMemoryVectorStore | QdrantVectorStore,
    embedder,
    qdrant_collection: str,
    vector_dim: int,
    lut_dir: Path | None,
    proxy_height: int,
    cpu_fallback: bool,
    runner: VideoRunner,
    shot_detector: ShotDetector | None = None,
    shot_detector_name: str | None = None,
    sample_interval_seconds: float = 1.0,
    min_segment_seconds: float = 30.0,
    target_segment_seconds: float = 60.0,
    max_segment_seconds: float = 90.0,
    keyframes_per_segment: int = 1,
    exiftool_path: Path | None = None,
    progress_callback: Callable[[VideoStageProgressEvent], None] | None = None,
    cancel_check: VideoProxyCancelCheck = None,
    force: bool = False,
) -> VideoProcessResult:
    metadata, lut = prepare_video_metadata(
        conn,
        asset=asset,
        source_path=source_path,
        runner=runner,
        lut_dir=lut_dir,
        exiftool_path=exiftool_path,
    )
    asset_id = asset["asset_id"]
    proxy_path = video_proxy_artifact_path(derived_dir, asset_id)
    vector_store.ensure_collection(qdrant_collection, vector_dim)
    if force:
        delete_video_proxy_artifact(conn, derived_dir=derived_dir, asset_id=asset_id)
        try:
            if proxy_path.is_file():
                proxy_path.unlink()
        except OSError:
            pass
        resolved_proxy = None
    else:
        resolved_proxy = resolve_existing_video_proxy(conn, derived_dir=derived_dir, asset_id=asset_id)
    if resolved_proxy is not None:
        proxy_path = resolved_proxy["path"]
        proxy_diagnostics = {
            "profile": resolved_proxy["proxy_action"],
            "proxy_action": resolved_proxy["proxy_action"],
            "decode": "cached",
            "lut": "cached",
            "scale": "cached",
            "encode": "cached",
            "gpu_lut": False,
            "fallback_errors": "",
        }
        if resolved_proxy["proxy_action"] == "cached_persistent_file":
            relative_path = proxy_path.relative_to(derived_dir).as_posix()
            upsert_video_proxy_artifact(
                conn,
                asset_id=asset_id,
                relative_path=relative_path,
                size_bytes=proxy_path.stat().st_size,
                generation_method="cached_persistent_file",
            )
    else:
        proxy_path.parent.mkdir(parents=True, exist_ok=True)
        proxy_diagnostics = render_video_proxy(
            asset=asset,
            source_path=source_path,
            proxy_path=proxy_path,
            runner=runner,
            lut=lut,
            proxy_height=proxy_height,
            cpu_fallback=cpu_fallback,
            progress_callback=progress_callback,
            cancel_check=cancel_check,
        )
        proxy_diagnostics["proxy_action"] = str(proxy_diagnostics.get("proxy_action") or "rendered_persistent_for_full_process")
        if proxy_path.is_file() and proxy_path.stat().st_size > 0:
            relative_path = proxy_path.relative_to(derived_dir).as_posix()
            upsert_video_proxy_artifact(
                conn,
                asset_id=asset_id,
                relative_path=relative_path,
                size_bytes=proxy_path.stat().st_size,
                generation_method=str(proxy_diagnostics.get("profile") or proxy_diagnostics["proxy_action"]),
            )
    record_proxy_diagnostics(conn, asset_id, proxy_diagnostics)
    segment_source_path = proxy_path if proxy_path.exists() else source_path
    if _uses_interest_segments(shot_detector_name) and shot_detector is None:
        shots = detect_video_interest_segments(
            conn,
            asset=asset,
            source_path=segment_source_path,
            metadata=metadata,
            runner=runner,
            embedder=embedder,
            temp_dir=temp_proxy_dir / "video_interest" / asset["asset_id"],
            sample_interval_seconds=sample_interval_seconds,
            min_segment_seconds=min_segment_seconds,
            target_segment_seconds=target_segment_seconds,
            max_segment_seconds=max_segment_seconds,
            keyframes_per_segment=keyframes_per_segment,
        )
    else:
        shots = detect_video_shots(
            conn,
            asset=asset,
            source_path=segment_source_path,
            metadata=metadata,
            runner=runner,
            shot_detector=shot_detector,
        )
    keyframes = extract_video_keyframes(
        conn,
        asset=asset,
        source_path=source_path,
        derived_dir=derived_dir,
        runner=runner,
        shots=shots,
        lut=lut,
    )
    embed_video_keyframes(
        conn,
        asset=asset,
        derived_dir=derived_dir,
        vector_store=vector_store,
        embedder=embedder,
        qdrant_collection=qdrant_collection,
        vector_dim=vector_dim,
        keyframes=keyframes,
    )
    conn.execute("UPDATE assets SET scan_status='indexed', scan_error=NULL, updated_at=CURRENT_TIMESTAMP WHERE asset_id=?", (asset["asset_id"],))
    conn.commit()
    return {"shots": len(shots), "keyframes": len(keyframes), "lut_status": lut.status, "proxy": proxy_diagnostics}


def _uses_interest_segments(shot_detector_name: str | None) -> bool:
    return (shot_detector_name or "openclip_kts").strip().lower() in {"openclip_kts", "interest", "interest_kts"}


