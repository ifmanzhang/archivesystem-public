from __future__ import annotations

from typing import TypedDict


class VideoSegmentPayload(TypedDict, total=False):
    segment_id: str
    segment_type: str
    locator_json: str
    ordinal: int
    status: str


class VideoAssetRow(TypedDict, total=False):
    asset_id: str
    root_id: str
    root_path: str
    relative_path: str
    media_type: str
    file_format: str
    scan_status: str
    video_codec: str | None
    video_width: int | None
    video_height: int | None
    video_duration_ms: int | None
    video_rotation: int | None
    video_color_space: str | None
    video_transfer: str | None
    video_lut_file: str | None


class VideoProgressEvent(TypedDict, total=False):
    profile: str | None
    fps_current: float | None
    fps_average: float | None
    decode_fps: float | None
    cuda_fps: float | None
    encode_fps: float | None
    frames_done: int
    frames_total: int
    total_frames: int
    stage: str


class VideoProxyResultDto(TypedDict, total=False):
    asset_id: str
    status: str
    cached: bool
    job_id: str | None
    size_bytes: int | None
    error: str | None


class VideoProxyDiagnosticDto(TypedDict, total=False):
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
    fallback_errors: str


class VideoLutDiagnosticDto(TypedDict, total=False):
    status: str
    rule_name: str | None
    lut_path: str | None


class VideoNativeStatusDto(TypedDict, total=False):
    available: bool
    playing: bool
    asset_id: str | None
    time_pos_ms: int | None
    duration_ms: int | None
    codec: str | None
    resolution: str | None
    error: str | None


class VideoShotsResultDto(TypedDict, total=False):
    asset_id: str
    shots: list[VideoSegmentPayload]


class VideoDiagnosticResultDto(TypedDict, total=False):
    scan_phase: str
    status: str
    safe_boundary: str
    action: str
    job_id: str
    processed_files: int
    updated_assets: int
    failed_files: int
    skipped_files: int


class VideoDiagnosticPayloadDto(TypedDict, total=False):
    proxy: VideoProxyDiagnosticDto
    lut: VideoLutDiagnosticDto
    native: VideoNativeStatusDto
    result: VideoStageResultDto | VideoDiagnosticResultDto


class VideoDiagnosticDto(TypedDict, total=False):
    profile: str
    stage: str
    status: str
    diagnostic: VideoDiagnosticPayloadDto


class VideoStageResultDto(TypedDict, total=False):
    job_id: str
    root_id: str
    job_type: str
    status: str
    scan_phase: str
    total_files: int
    processed_files: int
    updated_assets: int
    failed_files: int
    skipped_files: int
    error_message: str | None
