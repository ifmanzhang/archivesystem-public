from __future__ import annotations

from backend.app.domains.video.video_capabilities import parse_ffmpeg_capabilities
from backend.app.domains.video.video_dtos import VideoAssetRow, VideoKeyframeRecord, VideoProcessResult
from backend.app.domains.video.video_embeddings import embed_video_keyframes
from backend.app.domains.video.segments.video_interest import detect_video_interest_segments
from backend.app.domains.video.keyframes.video_keyframes import extract_video_keyframes, load_video_keyframes
from backend.app.domains.video.luts.video_luts import (
    BUILTIN_HLG_TO_REC709,
    DIRECT_REC709_PROXY,
    CubeLut,
    LutMatch,
    cube_lut_to_mpv_hook,
    ensure_gpu_lut_shader,
    is_builtin_hlg_to_rec709 as _is_builtin_hlg_to_rec709,
    is_direct_rec709_proxy as _is_direct_rec709_proxy,
    list_video_luts,
    lut_status,
    match_lut,
    read_cube_lut,
)
from backend.app.domains.video.proxy.video_metadata_proxy import prepare_video_metadata, record_proxy_diagnostics, render_video_proxy
from backend.app.domains.video.video_models import (
    VIDEO_INTEREST_SEGMENT,
    VIDEO_KEYFRAME_SEGMENT,
    VIDEO_KEYFRAME_TYPE,
    VIDEO_PROXY_TYPE,
    VIDEO_SHOT_SEGMENT,
    FfmpegCapabilities,
    ProxyDiagnostics,
    ShotDetector,
    ShotRange,
    VideoMetadata,
    VideoRunner,
)
from backend.app.domains.video.video_probe import parse_ffprobe_json
from backend.app.domains.video.video_processing import process_video_asset
from backend.app.domains.video.video_runner import LocalVideoRunner
from backend.app.domains.video.segments.video_segment_queries import detect_video_shots, load_video_segments, load_video_shots
from backend.app.domains.video.segments.video_shot_detectors import PySceneDetectShotDetector, TransNetV2ShotDetector

__all__ = (
    "FfmpegCapabilities",
    "LocalVideoRunner",
    "LutMatch",
    "ShotRange",
    "VIDEO_INTEREST_SEGMENT",
    "VIDEO_KEYFRAME_SEGMENT",
    "VIDEO_KEYFRAME_TYPE",
    "VIDEO_PROXY_TYPE",
    "VIDEO_SHOT_SEGMENT",
    "VideoAssetRow",
    "VideoKeyframeRecord",
    "VideoMetadata",
    "VideoProcessResult",
    "cube_lut_to_mpv_hook",
    "detect_video_interest_segments",
    "detect_video_shots",
    "embed_video_keyframes",
    "ensure_gpu_lut_shader",
    "extract_video_keyframes",
    "list_video_luts",
    "load_video_keyframes",
    "load_video_segments",
    "load_video_shots",
    "lut_status",
    "match_lut",
    "parse_ffmpeg_capabilities",
    "parse_ffprobe_json",
    "prepare_video_metadata",
    "process_video_asset",
    "read_cube_lut",
    "record_proxy_diagnostics",
    "render_video_proxy",
)
