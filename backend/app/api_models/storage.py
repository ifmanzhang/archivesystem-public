from __future__ import annotations

from typing import Any

from pydantic import Field

from ._base import IgnoreExtraRequestModel, ResponseContractModel


class StorageCleanupPlanRequest(IgnoreExtraRequestModel):
    root_id: str | None = None
    folder_path: str | None = None
    types: list[str] = Field(default_factory=list)


class StorageCleanupExecuteRequest(IgnoreExtraRequestModel):
    plan_id: str = Field(min_length=1)
    plan_hash: str = Field(min_length=1)


class StorageMaintenanceRequest(IgnoreExtraRequestModel):
    keep_recent_jobs: int = Field(default=30, ge=1, le=500)
    checkpoint: bool = True
    vacuum: bool = False
    cleanup_temp_video_proxies: bool = True
    cleanup_legacy_video_proxies: bool = True


class ArtifactSummaryItemResponse(ResponseContractModel):
    files: int
    bytes: int
    assets: int
    last_generated_at: str | None = None


class StorageSummaryResponse(ResponseContractModel):
    root_id: str | None = None
    folder_path: str
    artifacts: dict[str, ArtifactSummaryItemResponse]
    embeddings: dict[str, Any]
    scan_jobs: dict[str, int]


class JobItemStageStatusResponse(ResponseContractModel):
    stage: str
    status: str
    count: int


class JobItemStatsResponse(ResponseContractModel):
    total: int
    by_stage_status: list[JobItemStageStatusResponse]


class DatabaseStatsResponse(ResponseContractModel):
    db_bytes: int
    wal_bytes: int
    shm_bytes: int
    page_count: int
    freelist_count: int
    page_size: int
    estimated_pages_bytes: int
    free_pages_bytes: int


class StorageHealthResponse(ResponseContractModel):
    root_id: str | None = None
    folder_path: str
    assets: int
    images: int
    missing_files: int
    failed_assets: int
    thumbnails: int
    missing_thumbnails: int
    thumbnail_raw_embedded: int
    thumbnail_raw_decoded: int
    full_previews: int
    embeddings: int
    missing_embeddings: int
    missing_vectors: int
    model_id: str
    qdrant_collection: str
    orphan_temp_video_proxy_folders: int
    orphan_temp_video_proxy_bytes: int
    legacy_video_proxy_files: int
    legacy_video_proxy_bytes: int
    database: DatabaseStatsResponse
    job_items: JobItemStatsResponse


class CleanupPlanResponse(ResponseContractModel):
    plan_id: str
    plan_hash: str
    status: str
    root_id: str | None = None
    folder_path: str | None = None
    types: list[str] = Field(default_factory=list)
    expires_at: str | None = None
    matched_assets: int = 0
    artifact_files: int = 0
    artifact_bytes: int = 0
    embedding_points: int = 0
    scan_jobs: int = 0
    will_delete_original_media: bool = False
    error_message: str | None = None
    audit_id: str | None = None
    failures: list[dict[str, Any]] | None = None
    matched_types: list[dict[str, Any]] | None = None
    matched_groups: list[dict[str, Any]] | None = None
    sample_paths: list[str] | None = None
    safety_notes: list[str] | None = None


class StorageReconcileEmbeddingResponse(ResponseContractModel):
    qdrant_collection: str
    status: str
    count: int


class StorageReconcileResponse(ResponseContractModel):
    sqlite_embeddings: list[StorageReconcileEmbeddingResponse]
    qdrant_collections: list[str]
    qdrant_collection_counts: dict[str, int | None]
    qdrant_collection_errors: dict[str, str]
    qdrant_list_error: str | None
    orphan_collections: list[str]
    orphan_point_estimates: dict[str, int]
    verify_vectors: bool
    checked_points: int
    missing_points: int
    missing_point_samples: list[str]


class CompactJobHistoryResponse(ResponseContractModel):
    kept_recent_jobs: int
    compacted_jobs: int
    deleted_old_items: int
    deleted_terminal_pending_items: int


class LegacyVideoProxyCleanupResponse(ResponseContractModel):
    deleted_files: int
    deleted_bytes: int


class WalCheckpointResponse(ResponseContractModel):
    busy: int
    log: int
    checkpointed: int


class StorageMaintenanceResponse(ResponseContractModel):
    job_history: CompactJobHistoryResponse
    deleted_temp_video_proxy_folders: int
    legacy_video_proxies: LegacyVideoProxyCleanupResponse
    image_cluster_results: LegacyVideoProxyCleanupResponse
    wal_checkpoint: list[WalCheckpointResponse] | None
    vacuum: bool
    database: DatabaseStatsResponse
