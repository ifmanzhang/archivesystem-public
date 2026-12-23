from __future__ import annotations

import json
from pathlib import Path
from typing import Any, NotRequired, TypedDict

from backend.app.dtos.video import VideoDiagnosticDto, VideoDiagnosticPayloadDto, VideoDiagnosticResultDto, VideoStageResultDto


VIDEO_PROXY_DIAGNOSTIC_FIELDS = {
    "profile",
    "decode",
    "lut",
    "scale",
    "encode",
    "gpu_lut",
    "fps",
    "decode_fps",
    "cuda_fps",
    "encode_fps",
    "frames",
    "output",
    "output_pix_fmt",
    "output_bit_depth",
    "output_chroma",
    "plane_pack",
    "upload_mode",
    "buffer_pool",
    "pipeline",
    "zero_copy",
    "download",
    "zero_copy_fallback_reason",
    "batch_size",
    "pipeline_depth",
    "encoder_pool_frames",
    "worker_elapsed_ms",
    "fallback_errors",
    "proxy_action",
    "gpu_memory_before",
    "gpu_memory_after",
    "cancelled",
}

VIDEO_LUT_DIAGNOSTIC_FIELDS = {"status", "rule_name", "lut_path"}
VIDEO_STAGE_RESULT_FIELDS = {
    "job_id",
    "root_id",
    "job_type",
    "status",
    "scan_phase",
    "total_files",
    "processed_files",
    "updated_assets",
    "failed_files",
    "skipped_files",
    "error_message",
}
VIDEO_STAGE_PROGRESS_EVENT_FIELDS = {
    "stage",
    "asset_id",
    "profile",
    "fps_current",
    "fps_average",
    "decode_fps",
    "cuda_fps",
    "encode_fps",
    "frames_done",
    "frames_total",
    "total_frames",
}
VIDEO_STAGE_HANDLER_RESULT_FIELDS = {
    "asset_id",
    "stage",
    "updated_assets",
    "skipped_assets",
    "failed_assets",
    "diagnostic",
}
VIDEO_KEYFRAME_ARTIFACT_FIELDS = {
    "asset_id",
    "segment_id",
    "artifact_path",
    "keyframe_ms",
    "size_bytes",
    "generation_method",
}
VIDEO_NATIVE_STATUS_FIELDS = {
    "available",
    "playing",
    "asset_id",
    "time_pos_ms",
    "duration_ms",
    "codec",
    "resolution",
    "decode_path",
    "renderer",
    "dropped_frames",
    "lut_enabled",
    "lut_available",
    "lut_name",
    "lut_path_status",
    "filter_path",
    "error",
}
VIDEO_MPV_STATUS_FIELDS = VIDEO_NATIVE_STATUS_FIELDS


class VideoAssetRow(TypedDict, total=False):
    asset_id: str
    root_id: str
    root_path: str
    relative_path: str
    file_format: str
    content_signature: str
    media_type: str
    file_status: str
    scan_status: str
    scan_error: str | None
    camera_make: str
    camera_model: str
    video_codec: str
    video_width: int
    video_height: int
    video_duration_ms: int
    video_rotation: int
    video_color_space: str
    video_transfer: str
    video_lut_file: str | None
    metadata: dict[str, str]


class VideoKeyframeRecord(TypedDict, total=False):
    embedding_id: str
    path: Path
    segment_id: str
    asset_id: str
    signature: str
    locator: "VideoSegmentLocator"


class VideoKeyframeArtifact(TypedDict, total=False):
    asset_id: str
    segment_id: str
    artifact_path: str
    keyframe_ms: int
    size_bytes: int
    generation_method: str


class VideoSegmentLocator(TypedDict, total=False):
    source: str
    segment_type: str
    source_segment_type: str
    source_segment_id: str
    shot_index: int
    segment_index: int
    start_ms: int
    end_ms: int
    keyframe_ms: int
    keyframe_index: int
    ordinal: int


class VideoProxyDiagnostic(TypedDict, total=False):
    profile: str
    decode: str
    lut: str
    scale: str
    encode: str
    gpu_lut: bool
    fps: float
    decode_fps: float
    cuda_fps: float
    encode_fps: float
    frames: int
    output: str
    output_pix_fmt: str
    output_bit_depth: str
    output_chroma: str
    plane_pack: bool
    upload_mode: str
    buffer_pool: bool
    pipeline: str
    zero_copy: bool
    download: bool
    zero_copy_fallback_reason: str
    batch_size: int
    pipeline_depth: int
    encoder_pool_frames: int
    worker_elapsed_ms: int
    fallback_errors: str
    proxy_action: str
    gpu_memory_before: str
    gpu_memory_after: str
    cancelled: bool


class VideoEmbeddingPayload(TypedDict, total=False):
    asset_id: str
    segment_id: str
    model_id: str
    media_type: str
    segment_type: str
    shot_index: int
    segment_index: int
    source_segment_type: str
    start_ms: int
    end_ms: int
    keyframe_ms: int
    created_at: str


class VideoLutDiagnostic(TypedDict, total=False):
    status: str
    rule_name: str | None
    lut_path: str | None


class VideoStageProgressEvent(TypedDict, total=False):
    stage: str
    asset_id: str
    profile: str
    fps_current: float
    fps_average: float
    decode_fps: float
    cuda_fps: float
    encode_fps: float
    frames_done: int
    frames_total: int
    total_frames: int


class VideoStageHandlerResult(TypedDict, total=False):
    asset_id: str
    stage: str
    updated_assets: int
    skipped_assets: int
    failed_assets: int
    diagnostic: VideoDiagnosticDto


class VideoNativeStatus(TypedDict, total=False):
    available: bool
    playing: bool
    asset_id: str | None
    time_pos_ms: int | None
    duration_ms: int | None
    codec: str | None
    resolution: str | None
    decode_path: str | None
    renderer: str | None
    dropped_frames: int | None
    lut_enabled: bool
    lut_available: bool
    lut_name: str | None
    lut_path_status: str | None
    filter_path: str | None
    error: str | None


class VideoProcessResult(TypedDict):
    shots: int
    keyframes: int
    lut_status: str
    proxy: VideoProxyDiagnostic


class VideoStageResult(VideoStageResultDto, total=False):
    pass


# P34 allowlist: these normalizers sit at parser/runner boundaries and accept
# raw diagnostic dictionaries while returning typed payloads for the rest of the app.
def video_segment_locator(values: dict[str, Any] | None = None, **overrides: Any) -> VideoSegmentLocator:
    payload = {**(values or {}), **overrides}
    locator: VideoSegmentLocator = {}
    for key in ["source", "segment_type", "source_segment_type", "source_segment_id"]:
        if payload.get(key) is not None:
            locator[key] = str(payload[key])
    for key in ["shot_index", "segment_index", "start_ms", "end_ms", "keyframe_ms", "keyframe_index", "ordinal"]:
        if payload.get(key) is not None:
            locator[key] = int(payload[key])
    return locator


def parse_video_segment_locator(raw: str | dict[str, Any] | None) -> VideoSegmentLocator:
    if isinstance(raw, str):
        try:
            return video_segment_locator(json.loads(raw or "{}"))
        except Exception:
            return {}
    if isinstance(raw, dict):
        return video_segment_locator(raw)
    return {}


def serialize_video_segment_locator(locator: VideoSegmentLocator) -> str:
    return json.dumps(video_segment_locator(locator), sort_keys=True, separators=(",", ":"))


def proxy_diagnostic(values: dict[str, Any] | None = None, **overrides: Any) -> VideoProxyDiagnostic:
    payload = {**(values or {}), **overrides}
    diagnostic: VideoProxyDiagnostic = {}
    for key in [
        "profile",
        "decode",
        "lut",
        "scale",
        "encode",
        "output",
        "output_pix_fmt",
        "output_bit_depth",
        "output_chroma",
        "upload_mode",
        "pipeline",
        "zero_copy_fallback_reason",
        "fallback_errors",
        "proxy_action",
        "gpu_memory_before",
        "gpu_memory_after",
    ]:
        if payload.get(key) is not None:
            diagnostic[key] = str(payload[key])
    for key in ["gpu_lut", "plane_pack", "buffer_pool", "zero_copy", "download", "cancelled"]:
        if payload.get(key) is not None:
            diagnostic[key] = bool(payload[key])
    for key in ["fps", "decode_fps", "cuda_fps", "encode_fps"]:
        if payload.get(key) is not None:
            diagnostic[key] = float(payload[key])
    for key in ["frames", "batch_size", "pipeline_depth", "encoder_pool_frames", "worker_elapsed_ms"]:
        if payload.get(key) is not None:
            diagnostic[key] = int(payload[key])
    return diagnostic


def lut_match_diagnostic(lut: Any) -> VideoLutDiagnostic:
    lut_path = getattr(lut, "lut_path", None)
    return {
        "status": str(getattr(lut, "status", "")),
        "rule_name": getattr(lut, "rule_name", None),
        "lut_path": str(lut_path) if lut_path else None,
    }


def video_diagnostic(
    stage: str,
    status: str,
    diagnostic: VideoDiagnosticPayloadDto | None = None,
    *,
    profile: str = "",
) -> VideoDiagnosticDto:
    return {
        "profile": profile,
        "stage": stage,
        "status": status,
        "diagnostic": dict(diagnostic or {}),
    }


def video_stage_progress_event(values: dict[str, Any] | None = None, **overrides: Any) -> VideoStageProgressEvent:
    payload = {**(values or {}), **overrides}
    event: VideoStageProgressEvent = {}
    for key in ["stage", "asset_id", "profile"]:
        if payload.get(key) is not None:
            event[key] = str(payload[key])
    for key in ["fps_current", "fps_average", "decode_fps", "cuda_fps", "encode_fps"]:
        if payload.get(key) is not None:
            event[key] = float(payload[key])
    for key in ["frames_done", "frames_total", "total_frames"]:
        if payload.get(key) is not None:
            event[key] = int(payload[key])
    if "total_frames" not in event and "frames_total" in event:
        event["total_frames"] = event["frames_total"]
    if "frames_total" not in event and "total_frames" in event:
        event["frames_total"] = event["total_frames"]
    return event


def video_stage_handler_result(
    *,
    stage: str,
    asset_id: str,
    updated_assets: int = 0,
    skipped_assets: int = 0,
    failed_assets: int = 0,
    diagnostic: VideoDiagnosticDto | None = None,
) -> VideoStageHandlerResult:
    result: VideoStageHandlerResult = {
        "stage": stage,
        "asset_id": asset_id,
        "updated_assets": int(updated_assets),
        "skipped_assets": int(skipped_assets),
        "failed_assets": int(failed_assets),
    }
    if diagnostic is not None:
        result["diagnostic"] = diagnostic
    return result


def video_keyframe_artifact(
    *,
    asset_id: str,
    segment_id: str,
    artifact_path: str,
    keyframe_ms: int,
    size_bytes: int,
    generation_method: str,
) -> VideoKeyframeArtifact:
    return {
        "asset_id": asset_id,
        "segment_id": segment_id,
        "artifact_path": artifact_path,
        "keyframe_ms": int(keyframe_ms),
        "size_bytes": int(size_bytes),
        "generation_method": generation_method,
    }


def video_native_status(values: dict[str, Any] | None = None, **overrides: Any) -> VideoNativeStatus:
    payload = {**(values or {}), **overrides}
    status: VideoNativeStatus = {}
    for key in ["asset_id", "codec", "resolution", "decode_path", "renderer", "lut_name", "lut_path_status", "filter_path", "error"]:
        if payload.get(key) is not None:
            status[key] = str(payload[key])
    for key in ["available", "playing", "lut_enabled", "lut_available"]:
        if payload.get(key) is not None:
            status[key] = bool(payload[key])
    for key in ["time_pos_ms", "duration_ms", "dropped_frames"]:
        if payload.get(key) is not None:
            status[key] = int(payload[key])
    return status


def video_workflow_diagnostic(
    stage: str,
    status: str,
    *,
    profile: str = "",
    proxy: VideoProxyDiagnostic | dict[str, Any] | None = None,
    lut: VideoLutDiagnostic | dict[str, Any] | None = None,
    native: VideoNativeStatus | dict[str, Any] | None = None,
    result: VideoStageResultDto | VideoDiagnosticResultDto | None = None,
) -> VideoDiagnosticDto:
    diagnostic: VideoDiagnosticPayloadDto = {}
    if proxy is not None:
        diagnostic["proxy"] = proxy_diagnostic(proxy)
    if lut is not None:
        diagnostic["lut"] = dict(lut)
    if native is not None:
        diagnostic["native"] = video_native_status(native)
    if result is not None:
        diagnostic["result"] = dict(result)
    return video_diagnostic(stage, status, diagnostic, profile=profile)
