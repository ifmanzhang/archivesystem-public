from __future__ import annotations

from typing import NotRequired, TypedDict


class StorageCleanupPlanDto(TypedDict, total=False):
    plan_id: str
    plan_hash: str
    status: str
    root_id: str | None
    folder_path: str | None
    types: list[str]
    matched_assets: int
    artifact_files: int
    artifact_bytes: int
    embedding_points: int
    scan_jobs: int
    will_delete_original_media: bool
    expires_at: NotRequired[str | None]
    error_message: NotRequired[str | None]
    matched_types: NotRequired[list[dict]]
    matched_groups: NotRequired[list[dict]]
    sample_paths: NotRequired[list[str]]
    safety_notes: NotRequired[list[str]]


class StorageCleanupFailure(TypedDict, total=False):
    kind: str
    id: str
    error: str


class StorageCleanupExecuteResult(StorageCleanupPlanDto, total=False):
    audit_id: str
    failures: list[StorageCleanupFailure]


class StorageCleanupAuditCountsDto(TypedDict, total=False):
    deleted_artifacts: int
    deleted_embeddings: int
    deleted_scan_jobs: int
    failures: list[StorageCleanupFailure]


class StorageCleanupAuditDto(TypedDict, total=False):
    audit_id: str
    plan_id: str | None
    root_id: str | None
    folder_path: str | None
    types: list[str]
    counts: StorageCleanupAuditCountsDto
    bytes_deleted: int
    status: str
    error_message: str | None
    created_at: str


class StorageArtifactSummary(TypedDict, total=False):
    files: int
    bytes: int
    assets: int
    last_generated_at: str | None


class StorageArtifactSummaryRow(TypedDict, total=False):
    artifact_type: str
    file_count: int
    size_bytes: int
    asset_count: int
    last_generated_at: str | None


class StorageEmbeddingSummary(TypedDict, total=False):
    points: int
    assets: int
    last_generated_at: str | None


class StorageEmbeddingSummaryRow(TypedDict, total=False):
    point_count: int
    asset_count: int
    last_generated_at: str | None


class StorageScanJobSummary(TypedDict, total=False):
    historical: int


class StorageSummaryDto(TypedDict, total=False):
    root_id: str | None
    folder_path: str | None
    artifacts: dict[str, StorageArtifactSummary]
    embeddings: StorageEmbeddingSummary
    scan_jobs: StorageScanJobSummary


class StorageHealthDto(TypedDict, total=False):
    root_id: str | None
    folder_path: str | None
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
    database: DatabaseStatsDto
    job_items: JobItemStatsDto


class StorageAssetHealthRow(TypedDict, total=False):
    assets: int
    images: int
    missing_files: int
    failed_assets: int


class StorageThumbnailHealthRow(TypedDict, total=False):
    thumbnails: int
    raw_embedded: int
    raw_decoded: int


class StorageFullPreviewHealthRow(TypedDict, total=False):
    full_previews: int


class StorageEmbeddingHealthRow(TypedDict, total=False):
    embeddings: int
    missing_vectors: int


class StorageCleanupArtifact(TypedDict, total=False):
    artifact_id: str
    asset_id: str
    artifact_type: str
    artifact_path: str
    stored_artifact_path: str | None
    size_bytes: int


class StorageCleanupEmbedding(TypedDict, total=False):
    embedding_id: str
    asset_id: str
    qdrant_collection: str


class StorageCleanupJob(TypedDict, total=False):
    job_id: str
    root_id: str | None
    status: str


class StorageCleanupPayload(TypedDict, total=False):
    root_id: str | None
    folder_path: str | None
    types: list[str]
    asset_ids: list[str]
    artifacts: list[StorageCleanupArtifact]
    embeddings: list[StorageCleanupEmbedding]
    scan_jobs: list[StorageCleanupJob]


class StorageReconcileEmbeddingRow(TypedDict, total=False):
    embedding_id: str
    asset_id: str
    model_id: str
    qdrant_collection: str
    status: str


class JobItemStageStatusDto(TypedDict, total=False):
    stage: str
    status: str
    count: int


class WalCheckpointRow(TypedDict, total=False):
    busy: int
    log: int
    checkpointed: int


class StorageReconcileDto(TypedDict, total=False):
    sqlite_embeddings: list[StorageReconcileEmbeddingRow]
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


class VerifyEmbeddingStatusResult(TypedDict, total=False):
    checked_embeddings: int
    missing_vectors: int
    updated_records: int
    restored_records: int


class CompactJobHistoryResult(TypedDict, total=False):
    kept_recent_jobs: int
    compacted_jobs: int
    deleted_old_items: int
    deleted_terminal_pending_items: int


class LegacyVideoProxyCleanupResult(TypedDict, total=False):
    deleted_files: int
    deleted_bytes: int


class DatabaseStatsDto(TypedDict, total=False):
    db_bytes: int
    wal_bytes: int
    shm_bytes: int
    page_count: int
    freelist_count: int
    page_size: int
    estimated_pages_bytes: int
    free_pages_bytes: int


class JobItemStatsDto(TypedDict, total=False):
    total: int
    by_stage_status: list[JobItemStageStatusDto]


class StorageMaintenanceResult(TypedDict, total=False):
    job_history: CompactJobHistoryResult
    deleted_temp_video_proxy_folders: int
    legacy_video_proxies: LegacyVideoProxyCleanupResult
    image_cluster_results: LegacyVideoProxyCleanupResult
    wal_checkpoint: list[WalCheckpointRow] | None
    vacuum: bool
    database: DatabaseStatsDto


class ArchivePackagePlanDto(TypedDict, total=False):
    plan_id: str
    plan_hash: str
    status: str
    package_name: str
    package_path: str
    report_path: str | None
    created_at: str
    expires_at: str
    encrypted: bool
    encryption_mode: str
    compression: str
    estimated_bytes: int
    contents: list[dict]
    readiness: dict
    sevenzip: dict
    warnings: list[str]
    errors: list[str]
    can_execute: bool
    error_message: str | None


class ArchivePackageRestorePreflightDto(TypedDict, total=False):
    status: str
    package_path: str
    readable: bool
    encrypted: bool
    encryption_mode: str
    compatible: bool
    summary: dict
    manifest: dict | None
    errors: list[str]
    warnings: list[str]
    sevenzip: dict
