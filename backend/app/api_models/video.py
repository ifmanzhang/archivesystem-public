from __future__ import annotations

from pydantic import Field

from ._base import IgnoreExtraRequestModel, ResponseContractModel


class VideoKeyframeResponse(ResponseContractModel):
    segment_id: str
    keyframe_ms: int | None = None
    embedding_status: str
    artifact_status: str


class VideoShotResponse(ResponseContractModel):
    shot_index: int
    segment_index: int | None = None
    segment_type: str | None = None
    source: str | None = None
    start_ms: int | None = None
    end_ms: int | None = None
    keyframes: list[VideoKeyframeResponse] = Field(default_factory=list)


class VideoShotsResponse(ResponseContractModel):
    asset_id: str
    shots: list[VideoShotResponse]


class VideoProxyStatusResponse(ResponseContractModel):
    asset_id: str
    status: str
    cached: bool | None = None
    size_bytes: int | None = None
    job_id: str | None = None
    error: str | None = None


class VideoLutStatusResponse(ResponseContractModel):
    configured: bool
    rules: int
    lut_files: int
    directory: str
    luts: list[dict[str, str]] | None = None


class VideoProcessRequest(IgnoreExtraRequestModel):
    root_id: str | None = None
    folder_path: str | None = None
    asset_id: str | None = None
    limit: int | None = None
    force: bool = False
    shot_detector: str | None = None
    cut_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    gradual_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    min_shot_frames: int | None = Field(default=None, ge=1)
    merge_gap_frames: int | None = Field(default=None, ge=0)
    sample_interval_seconds: float | None = Field(default=None, gt=0)
    min_segment_seconds: float | None = Field(default=None, gt=0)
    target_segment_seconds: float | None = Field(default=None, gt=0)
    max_segment_seconds: float | None = Field(default=None, gt=0)
    keyframes_per_segment: int | None = Field(default=None, ge=1)


class VideoLutSelectionRequest(IgnoreExtraRequestModel):
    lut_file: str | None = None
