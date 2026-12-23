from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from ._base import RequestContractModel, ResponseContractModel

from .assets import AssetResponse
from .catalog import BulkActionFailureResponse, BulkTagMode

ImageClusterSimilarityPreset = Literal["balanced_visual", "near_duplicate", "semantic", "color_mood", "time_place"]


ImageClusterMissingVectorPolicy = Literal["generate", "skip", "cancel"]


ImageClusterLargeScopePolicy = Literal["degraded", "full", "cancel"]


ImageClusterWeightSource = Literal["preset", "custom"]


ImageClusterGroupStatus = Literal["active", "ignored", "fixed", "saved", "reviewed", "superseded"]


ImageClusterDecision = Literal[
    "ignore",
    "unignore",
    "fix",
    "unfix",
    "save_collection",
    "review",
    "unreview",
    "tag_append",
    "tag_replace",
    "tag_remove",
    "cannot_link",
    "must_link",
]


ImageClusterRefreshMode = Literal["incremental", "full"]


class ImageClusterSimilarityWeightsRequest(RequestContractModel):
    openclip: float | None = None
    dinov2: float | None = None
    color: float | None = None
    near_duplicate_hash: float | None = None
    composition_edges: float | None = None
    crop_local: float | None = None
    texture: float | None = None
    exif_time_device: float | None = None


class ImageClusterSimilarityWeightsResponse(ResponseContractModel):
    openclip: float = 0
    dinov2: float = 0
    color: float = 0
    near_duplicate_hash: float = 0
    composition_edges: float = 0
    crop_local: float = 0
    texture: float = 0
    exif_time_device: float = 0


class ImageClusterSimilarityProfileResponse(ResponseContractModel):
    preset: ImageClusterSimilarityPreset = "balanced_visual"
    preset_label: str = "视觉综合"
    weights: ImageClusterSimilarityWeightsResponse
    weight_source: ImageClusterWeightSource = "preset"
    active_features: list[str] = Field(default_factory=list)


class ImageClusterFeatureAvailabilityResponse(ResponseContractModel):
    feature_id: str
    label: str
    available: bool
    reason: str | None = None
    available_images: int | None = None
    missing_images: int | None = None


class ImageClusterWeightedSimilaritySummaryResponse(ResponseContractModel):
    active_weight_total: float = 0
    normalized_weights: dict[str, float] = Field(default_factory=dict)
    note: str | None = None


class ImageClusterMapLayoutResponse(ResponseContractModel):
    method: str
    random_seed: int | None = None
    coordinate_space: str = "unit_cube"
    point_count: int = 0


class ImageClusterMapNodeResponse(ResponseContractModel):
    asset_id: str
    cluster_id: str | None = None
    role: Literal["representative", "member", "singleton"]
    asset: AssetResponse | None = None
    x: float
    y: float
    z: float = 0.5
    similarity_to_representative: float | None = None


class ImageClusterMapEdgeResponse(ResponseContractModel):
    cluster_id: str | None = None
    source_asset_id: str
    target_asset_id: str
    similarity: float


class ImageClusterCreateRequest(RequestContractModel):
    root_id: str
    folder_path: str | None = None
    media_types: list[str] = Field(default_factory=list)
    tag: str | None = None
    camera_model_include: list[str] = Field(default_factory=list)
    camera_model_exclude: list[str] = Field(default_factory=list)
    lens_model_include: list[str] = Field(default_factory=list)
    lens_model_exclude: list[str] = Field(default_factory=list)
    file_format_include: list[str] = Field(default_factory=list)
    file_format_exclude: list[str] = Field(default_factory=list)
    shot_year_include: list[str] = Field(default_factory=list)
    shot_year_exclude: list[str] = Field(default_factory=list)
    shot_month_include: list[str] = Field(default_factory=list)
    shot_month_exclude: list[str] = Field(default_factory=list)
    shot_day_include: list[str] = Field(default_factory=list)
    shot_day_exclude: list[str] = Field(default_factory=list)
    saved_view_id: str | None = None
    quick_view_id: str | None = None
    asset_ids: list[str] = Field(default_factory=list)
    tightness: Literal["strict", "standard", "loose"] = "standard"
    similarity_preset: ImageClusterSimilarityPreset = "balanced_visual"
    similarity_weights: ImageClusterSimilarityWeightsRequest | None = None
    missing_vector_policy: ImageClusterMissingVectorPolicy = "skip"
    large_scope_policy: ImageClusterLargeScopePolicy = "degraded"


class ImageClusterJobResponse(ResponseContractModel):
    job_id: str
    root_id: str
    status: str
    scan_phase: str
    run_id: str | None = None
    tightness: Literal["strict", "standard", "loose"]
    similarity_profile: ImageClusterSimilarityProfileResponse | None = None
    algorithm_mode: str | None = None
    result_ready: bool
    result_path: str | None = None
    total_images: int | None = None
    vector_images: int | None = None
    missing_vectors: int | None = None
    clustered_images: int | None = None
    singleton_images: int | None = None
    cluster_count: int | None = None
    error_message: str | None = None
    progress: dict[str, Any] | None = None


class ImageClusterNodeResponse(ResponseContractModel):
    asset: AssetResponse
    role: Literal["representative", "member", "singleton"]
    similarity_to_representative: float | None = None


class ImageClusterEdgeResponse(ResponseContractModel):
    source_asset_id: str
    target_asset_id: str
    similarity: float


class ImageClusterGroupResponse(ResponseContractModel):
    cluster_id: str
    group_id: str | None = None
    canonical_group_id: str | None = None
    label: str
    status: ImageClusterGroupStatus | None = None
    reviewed: bool | None = None
    collection_id: str | None = None
    size: int
    average_similarity: float | None = None
    max_similarity: float | None = None
    representative_asset_id: str | None = None
    preview_nodes: list[ImageClusterNodeResponse]
    preview_edges: list[ImageClusterEdgeResponse]
    edge_count: int


class ImageClusterSingletonSummaryResponse(ResponseContractModel):
    count: int
    preview_nodes: list[ImageClusterNodeResponse]


class ImageClusterResultResponse(ResponseContractModel):
    job: ImageClusterJobResponse
    run_id: str | None = None
    generated_at: str | None = None
    scope_label: str | None = None
    scope_hash: str | None = None
    model_id: str | None = None
    qdrant_collection: str | None = None
    tightness: Literal["strict", "standard", "loose"]
    similarity_profile: ImageClusterSimilarityProfileResponse | None = None
    feature_availability: list[ImageClusterFeatureAvailabilityResponse] = Field(default_factory=list)
    weighted_similarity_summary: ImageClusterWeightedSimilaritySummaryResponse | None = None
    missing_vector_policy: ImageClusterMissingVectorPolicy | None = None
    large_scope_policy: ImageClusterLargeScopePolicy | None = None
    algorithm_mode: str | None = None
    stale: bool | None = None
    total_images: int
    vector_images: int
    missing_vectors: int
    clustered_images: int
    singleton_images: int
    cluster_count: int
    warnings: list[str] = Field(default_factory=list)
    map_layout: ImageClusterMapLayoutResponse | None = None
    map_nodes: list[ImageClusterMapNodeResponse] = Field(default_factory=list)
    map_edges: list[ImageClusterMapEdgeResponse] = Field(default_factory=list)
    clusters: list[ImageClusterGroupResponse]
    singletons: ImageClusterSingletonSummaryResponse


class ImageClusterGroupPageResponse(ResponseContractModel):
    job_id: str
    cluster_id: str
    page: int
    page_size: int
    total: int
    nodes: list[ImageClusterNodeResponse]
    edges: list[ImageClusterEdgeResponse]


class ImageClusterRunResponse(ResponseContractModel):
    run_id: str
    job_id: str | None = None
    root_id: str
    scope_hash: str
    scope_label: str
    settings_hash: str
    model_id: str
    qdrant_collection: str
    tightness: Literal["strict", "standard", "loose"] | str
    similarity_preset: ImageClusterSimilarityPreset | str
    similarity_weights: dict[str, Any] = Field(default_factory=dict)
    algorithm_mode: str | None = None
    status: str
    generated_at: str
    created_at: str | None = None
    updated_at: str | None = None
    summary: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    status_counts: dict[str, int] = Field(default_factory=dict)


class ImageClusterRunGroupsResponse(ResponseContractModel):
    run: ImageClusterRunResponse
    page: int
    page_size: int
    total: int
    items: list[ImageClusterGroupResponse]


class ImageClusterDecisionRequest(RequestContractModel):
    decision: ImageClusterDecision
    payload: dict[str, Any] = Field(default_factory=dict)


class ImageClusterDecisionResponse(ResponseContractModel):
    decision_id: str | None = None
    run_id: str
    group_id: str | None = None
    decision: ImageClusterDecision | str
    group: ImageClusterGroupResponse | None = None
    target_type: str | None = None
    target_key: str | None = None


class ImageClusterBulkDecisionRequest(RequestContractModel):
    group_ids: list[str] = Field(default_factory=list)
    decision: ImageClusterDecision
    payload: dict[str, Any] = Field(default_factory=dict)


class ImageClusterSaveCollectionRequest(RequestContractModel):
    mode: Literal["create", "existing"] = "create"
    collection_name: str | None = None
    collection_id: str | None = None
    asset_ids: list[str] | None = None


class ImageClusterTagGroupRequest(RequestContractModel):
    mode: BulkTagMode = "append"
    tags: list[str] = Field(default_factory=list)
    asset_ids: list[str] | None = None


class ImageClusterBulkActionResponse(ResponseContractModel):
    batch_id: str | None = None
    run_id: str
    action: str
    status: Literal["completed", "partial", "failed"] | str
    updated_count: int = 0
    added_count: int = 0
    skipped_count: int = 0
    failed: list[BulkActionFailureResponse] = Field(default_factory=list)
    result: dict[str, Any] = Field(default_factory=dict)


class ImageClusterExplanationFeatureResponse(ResponseContractModel):
    feature_id: str
    label: str
    weight: float
    raw_score: float | None = None
    normalized_weight: float
    contribution: float
    available: bool


class ImageClusterEdgeExplanationResponse(ResponseContractModel):
    source_asset_id: str
    target_asset_id: str
    similarity: float
    features: list[ImageClusterExplanationFeatureResponse] = Field(default_factory=list)
    missing_features: list[str] = Field(default_factory=list)
    summary: str | None = None
    caveats: list[str] = Field(default_factory=list)


class ImageClusterExplanationEdgeResponse(ResponseContractModel):
    source_asset_id: str
    target_asset_id: str
    similarity: float
    explanation: ImageClusterEdgeExplanationResponse


class ImageClusterExplanationResponse(ResponseContractModel):
    run_id: str
    group_id: str
    representative_asset_id: str | None = None
    summary: str
    edges: list[ImageClusterExplanationEdgeResponse] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ImageClusterRefreshRequest(RequestContractModel):
    mode: ImageClusterRefreshMode = "incremental"


class ImageClusterRefreshResponse(ResponseContractModel):
    run_id: str
    mode: ImageClusterRefreshMode
    requires_full_rerun: bool = False
    message: str
