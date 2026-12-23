from __future__ import annotations

from typing import Any, NotRequired, TypedDict


class AssetMetadata(TypedDict, total=False):
    key: str
    value: str


class AssetSegmentDto(TypedDict, total=False):
    segment_id: str
    segment_type: str
    locator_json: str
    ordinal: int
    status: str


class AssetSegmentRow(AssetSegmentDto, total=False):
    created_at: str


class AssetPublic(TypedDict, total=False):
    asset_id: str
    root_id: str
    root_name: str
    relative_path: str
    media_type: str
    file_format: str
    scan_status: str
    segment_id: NotRequired[str | None]
    segment_type: NotRequired[str | None]
    segment_label: NotRequired[str | None]
    shot_index: NotRequired[int | None]
    start_ms: NotRequired[int | None]
    end_ms: NotRequired[int | None]
    keyframe_ms: NotRequired[int | None]
    score: NotRequired[float]
    model_id: NotRequired[str | None]
    size_bytes: NotRequired[int]
    mtime_ns: NotRequired[int]
    is_raw: NotRequired[bool]
    camera_make: NotRequired[str | None]
    camera_model: NotRequired[str | None]
    lens_model: NotRequired[str | None]
    shot_at: NotRequired[str | None]
    scan_error: NotRequired[str | None]
    file_status: NotRequired[str]
    updated_at: NotRequired[str]
    tags: NotRequired[list[str]]
    segments: NotRequired[list[AssetSegmentDto]]
    thumbnail_status: NotRequired[str | None]
    embedding_status: NotRequired[str | None]
    embedding_model_id: NotRequired[str | None]
    # P34 allowlist: raw extractor metadata can include vendor-specific keys before API serialization.
    metadata: NotRequired[dict[str, str] | list[AssetMetadata] | dict[str, Any]]


class AssetListResult(TypedDict, total=False):
    items: list[AssetPublic]
    total: int
    page: int
    page_size: int
    next_cursor: str | None


class AssetPageDto(AssetListResult, total=False):
    pass


class FacetBucket(TypedDict):
    value: str
    count: int


class AssetFilterBucket(FacetBucket):
    pass


class MetadataFacets(TypedDict):
    camera_makes: list[FacetBucket]
    camera_models: list[FacetBucket]
    lens_models: list[FacetBucket]
    file_formats: list[FacetBucket]
    scan_statuses: list[FacetBucket]
    shot_years: list[FacetBucket]
    shot_months: list[FacetBucket]
    shot_days: list[FacetBucket]


class CatalogFacetsDto(MetadataFacets):
    pass


class CatalogTag(TypedDict, total=False):
    tag: str
    count: int


class CatalogCollection(TypedDict, total=False):
    collection_id: str
    name: str
    count: int
    created_at: str


class PreviewHistogramDto(TypedDict):
    bins: int
    r: list[int]
    g: list[int]
    b: list[int]
    max_count: int


class CollectionItemResult(TypedDict, total=False):
    collection_id: str
    asset_id: str


class CatalogBulkFailure(TypedDict, total=False):
    asset_id: str
    error: str


class BulkTagResult(TypedDict, total=False):
    updated_count: int
    failed: list[CatalogBulkFailure]


class BulkCollectionItemsResult(TypedDict, total=False):
    collection_id: str
    added_count: int
    skipped_count: int
    failed: list[CatalogBulkFailure]


class CollectionWithItemsResult(BulkCollectionItemsResult, total=False):
    collection: CatalogCollection


class PreviewResultDto(TypedDict, total=False):
    asset_id: str
    status: str
    artifact_type: str
    relative_path: NotRequired[str]
    size_bytes: NotRequired[int | None]
    generation_method: NotRequired[str | None]
    width: NotRequired[int | None]
    height: NotRequired[int | None]
    cached: NotRequired[bool]
    error: NotRequired[str | None]
    preview_url: NotRequired[str]
    histogram: NotRequired[PreviewHistogramDto]


class AdjustmentCurvePointDto(TypedDict):
    x: int
    y: int


class AdjustmentCurvesDto(TypedDict, total=False):
    luma: list[AdjustmentCurvePointDto]
    r: list[AdjustmentCurvePointDto]
    g: list[AdjustmentCurvePointDto]
    b: list[AdjustmentCurvePointDto]


class ImageAdjustmentParams(TypedDict, total=False):
    temperature_kelvin: float
    # Legacy v1 key accepted during normalization only.
    temperature: NotRequired[float]
    tint: float
    exposure_ev: float
    # Legacy v1 key accepted during normalization only.
    exposure: NotRequired[float]
    contrast: float
    saturation: float
    curves: AdjustmentCurvesDto


class AdjustmentBaselineDto(TypedDict, total=False):
    temperature_kelvin: float
    tint: float
    source: str
    working_domain: str


class AssetAdjustmentRecord(TypedDict, total=False):
    asset_id: str
    adjustments: ImageAdjustmentParams
    baseline: AdjustmentBaselineDto
    working_domain: str
    version: int
    updated_at: str | None
    is_default: bool


class AdjustmentBatchItemResult(TypedDict, total=False):
    asset_id: str
    status: str
    reason: str | None


class AdjustmentBatchResult(TypedDict, total=False):
    source_asset_id: str | None
    source_version: int | None
    preset_id: str | None
    preset_name: str | None
    copied: int
    applied: int
    skipped: int
    results: list[AdjustmentBatchItemResult]


class AssetThumbnailArtifactRow(TypedDict, total=False):
    artifact_id: str
    artifact_path: str | None
    generation_method: str | None
    stored_artifact_path: str | None
    relative_path: str | None
    thumbnail_path: str | None
    sidecar_path: str


class ApiServiceResult(TypedDict, total=False):
    status: str
    message: NotRequired[str]
    asset_id: NotRequired[str]
    root_id: NotRequired[str | None]
    folder_path: NotRequired[str | None]
