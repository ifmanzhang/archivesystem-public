from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from backend.app.infrastructure.exiftool.metadata import extract_metadata
from backend.app.domains.video.video_dtos import VideoAssetRow, VideoProxyDiagnostic, VideoStageProgressEvent, lut_match_diagnostic, proxy_diagnostic
from backend.app.domains.video.luts.video_luts import LutMatch, match_lut, proxy_color_transform_available
from backend.app.domains.video.video_models import VideoMetadata, VideoRunner
from backend.app.domains.video.video_proxy_cancel import VideoProxyCancelCheck, check_video_proxy_cancelled


def prepare_video_metadata(
    conn,
    *,
    asset: VideoAssetRow,
    source_path: Path,
    runner: VideoRunner,
    lut_dir: Path | None,
    exiftool_path: Path | None = None,
) -> tuple[VideoMetadata, LutMatch]:
    metadata_obj = runner.probe(source_path)
    metadata = metadata_obj.as_metadata()
    exif_metadata: dict[str, str] = {}
    if exiftool_path:
        exif_metadata, exif_error = extract_metadata(source_path, exiftool_path)
        if exif_error:
            upsert_metadata(conn, asset["asset_id"], {"exiftool_error": exif_error})
    merged_metadata = dict(metadata)
    for key, value in exif_metadata.items():
        if not value:
            continue
        if key == "bit_depth" and metadata.get("bit_depth"):
            continue
        merged_metadata[key] = value
    upsert_metadata(conn, asset["asset_id"], merged_metadata)
    lut = match_lut(
        {
            **merged_metadata,
            **_manual_lut_metadata(conn, asset["asset_id"]),
            "camera_make": asset.get("camera_make") or merged_metadata.get("camera_make") or "",
            "camera_model": asset.get("camera_model") or merged_metadata.get("camera_model") or "",
        },
        lut_dir,
    )
    lut_diagnostic = lut_match_diagnostic(lut)
    upsert_metadata(conn, asset["asset_id"], {"lut_status": lut.status, "lut_rule": lut.rule_name or ""})
    upsert_metadata(conn, asset["asset_id"], {"lut_diagnostic_status": lut_diagnostic["status"]})
    return metadata_obj, lut


def _manual_lut_metadata(conn, asset_id: str) -> dict[str, str]:
    # 用户在检查面板里手动选的 LUT 只存在 asset_metadata，探测和 EXIF 结果里没有，不补进来手动选择就不生效。
    rows = conn.execute(
        "SELECT key, value FROM asset_metadata WHERE asset_id=? AND key IN ('manual_lut_file', 'manual_lut_rule')",
        (asset_id,),
    ).fetchall()
    return {row["key"]: row["value"] for row in rows}


def render_video_proxy(
    *,
    asset: VideoAssetRow,
    source_path: Path,
    proxy_path: Path,
    runner: VideoRunner,
    lut: LutMatch,
    proxy_height: int,
    cpu_fallback: bool,
    force: bool = False,
    progress_callback: Callable[[VideoStageProgressEvent], None] | None = None,
    cancel_check: VideoProxyCancelCheck = None,
) -> VideoProxyDiagnostic:
    del asset
    check_video_proxy_cancelled(cancel_check)
    if not proxy_color_transform_available(lut):
        raise RuntimeError("video proxy requires a matched or manually selected LUT")
    if force and proxy_path.exists():
        proxy_path.unlink()
    if proxy_path.exists():
        return proxy_diagnostic(
            profile="cached",
            proxy_action="cached_existing_target",
            decode="unknown",
            lut="unknown",
            scale="unknown",
            encode="unknown",
            gpu_lut=False,
        )
    try:
        return proxy_diagnostic(
            runner.render_proxy(
                source_path,
                proxy_path,
                lut,
                height=proxy_height,
                cpu_fallback=cpu_fallback,
                progress_callback=progress_callback,
                cancel_check=cancel_check,
            )
        )
    except TypeError:
        try:
            return proxy_diagnostic(
                runner.render_proxy(
                    source_path,
                    proxy_path,
                    lut,
                    height=proxy_height,
                    cpu_fallback=cpu_fallback,
                    progress_callback=progress_callback,
                )
            )
        except TypeError:
            return proxy_diagnostic(runner.render_proxy(source_path, proxy_path, lut, height=proxy_height, cpu_fallback=cpu_fallback))


def record_proxy_diagnostics(conn, asset_id: str, diagnostics: VideoProxyDiagnostic) -> None:
    upsert_proxy_diagnostics(conn, asset_id, diagnostics)


def upsert_metadata(conn, asset_id: str, metadata: dict[str, str]) -> None:
    for key, value in metadata.items():
        if value:
            conn.execute(
                """
                INSERT INTO asset_metadata(asset_id, key, value)
                VALUES (?, ?, ?)
                ON CONFLICT(asset_id, key) DO UPDATE SET value=excluded.value
                """,
                (asset_id, key, str(value)),
            )


def upsert_proxy_diagnostics(conn, asset_id: str, diagnostics: VideoProxyDiagnostic) -> None:
    upsert_metadata(
        conn,
        asset_id,
        {
            "video_proxy_profile": str(diagnostics.get("profile") or ""),
            "video_proxy_decode": str(diagnostics.get("decode") or ""),
            "video_proxy_lut": str(diagnostics.get("lut") or ""),
            "video_proxy_scale": str(diagnostics.get("scale") or ""),
            "video_proxy_encode": str(diagnostics.get("encode") or ""),
            "video_proxy_gpu_lut": "1" if diagnostics.get("gpu_lut") is True else "0",
            "video_proxy_fps": str(diagnostics.get("fps") or ""),
            "video_proxy_decode_fps": str(diagnostics.get("decode_fps") or ""),
            "video_proxy_cuda_fps": str(diagnostics.get("cuda_fps") or ""),
            "video_proxy_encode_fps": str(diagnostics.get("encode_fps") or ""),
            "video_proxy_frames": str(diagnostics.get("frames") or ""),
            "video_proxy_output": str(diagnostics.get("output") or ""),
            "video_proxy_output_pix_fmt": str(diagnostics.get("output_pix_fmt") or ""),
            "video_proxy_output_bit_depth": str(diagnostics.get("output_bit_depth") or ""),
            "video_proxy_output_chroma": str(diagnostics.get("output_chroma") or ""),
            "video_proxy_plane_pack": "1" if diagnostics.get("plane_pack") is True else "0",
            "video_proxy_upload_mode": str(diagnostics.get("upload_mode") or ""),
            "video_proxy_buffer_pool": "1" if diagnostics.get("buffer_pool") is True else "0",
            "video_proxy_pipeline": str(diagnostics.get("pipeline") or ""),
            "video_proxy_zero_copy": "1" if diagnostics.get("zero_copy") is True else "0",
            "video_proxy_download": "1" if diagnostics.get("download") is True else "0",
            "video_proxy_zero_copy_fallback_reason": str(diagnostics.get("zero_copy_fallback_reason") or ""),
            "video_proxy_batch_size": str(diagnostics.get("batch_size") or ""),
            "video_proxy_pipeline_depth": str(diagnostics.get("pipeline_depth") or ""),
            "video_proxy_encoder_pool_frames": str(diagnostics.get("encoder_pool_frames") or ""),
            "video_proxy_worker_elapsed_ms": str(diagnostics.get("worker_elapsed_ms") or ""),
            "video_proxy_fallback_errors": str(diagnostics.get("fallback_errors") or ""),
            "video_proxy_action": str(diagnostics.get("proxy_action") or ""),
            "video_proxy_gpu_memory_before": str(diagnostics.get("gpu_memory_before") or ""),
            "video_proxy_gpu_memory_after": str(diagnostics.get("gpu_memory_after") or ""),
            "video_proxy_cancelled": "1" if diagnostics.get("cancelled") is True else "0",
        },
    )
