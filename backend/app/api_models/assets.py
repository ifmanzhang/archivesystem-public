from __future__ import annotations

from typing import Any

from ._base import IgnoreExtraRequestModel, ResponseContractModel


class AssetResponse(ResponseContractModel):
    asset_id: str
    root_id: str
    root_name: str | None = None
    relative_path: str
    size_bytes: int
    mtime_ns: int
    file_format: str
    media_type: str
    is_raw: bool | None = None
    camera_make: str | None = None
    camera_model: str | None = None
    lens_model: str | None = None
    shot_at: str | None = None
    scan_status: str
    scan_error: str | None = None
    file_status: str | None = None
    thumbnail_status: str | None = None
    embedding_status: str | None = None
    embedding_model_id: str | None = None
    model_id: str | None = None
    updated_at: str
    score: float | None = None
    segment_id: str | None = None
    segment_type: str | None = None
    segment_label: str | None = None
    shot_index: int | None = None
    start_ms: int | None = None
    end_ms: int | None = None
    keyframe_ms: int | None = None
    tags: list[str] | None = None
    metadata: dict[str, str] | None = None
    segments: list[dict[str, Any]] | None = None


class AssetPageResponse(ResponseContractModel):
    items: list[AssetResponse]
    total: int
    page: int
    page_size: int
    next_cursor: str | None = None


class PreviewHistogramResponse(ResponseContractModel):
    bins: int
    r: list[int]
    g: list[int]
    b: list[int]
    max_count: int


class FullPreviewResponse(ResponseContractModel):
    asset_id: str
    status: str
    artifact_type: str | None = None
    size_bytes: int | None = None
    generation_method: str | None = None
    width: int | None = None
    height: int | None = None
    cached: bool | None = None
    error: str | None = None
    relative_path: str | None = None
    preview_url: str | None = None
    histogram: PreviewHistogramResponse | None = None
    diagnostics: dict[str, Any] | None = None


class FullPreviewRequest(IgnoreExtraRequestModel):
    mode: str = "best"
