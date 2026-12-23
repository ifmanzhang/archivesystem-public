from __future__ import annotations

from typing import Any

from pydantic import Field

from ._base import IgnoreExtraRequestModel, ResponseContractModel


class QueuedJobResponse(ResponseContractModel):
    queued: bool
    root_id: str | None = None
    asset_id: str | None = None
    stage: str | None = None
    job_id: str | None = None


class CanonicalJobResponse(ResponseContractModel):
    job_id: str
    job_kind: str
    status: str
    phase: str
    root_id: str | None = None
    asset_id: str | None = None
    folder_path: str | None = None
    scope_json: str | None = None
    options_json: str | None = None
    total_items: int = 0
    processed_items: int = 0
    success_items: int = 0
    failed_items: int = 0
    skipped_items: int = 0
    progress_json: str | None = None
    retry_of_job_id: str | None = None
    attempt_index: int = 1
    retry_policy_json: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    failure_category: str | None = None
    severity: str | None = None
    retryable: int = 0
    requires_user_action: int = 0
    report_path: str | None = None
    result_path: str | None = None
    created_at: str | None = None
    queued_at: str | None = None
    started_at: str | None = None
    paused_at: str | None = None
    finished_at: str | None = None
    last_heartbeat_at: str | None = None


class CanonicalJobItemResponse(ResponseContractModel):
    item_id: str
    job_id: str
    stage: str
    status: str
    asset_id: str | None = None
    relative_path: str | None = None
    source_json: str | None = None
    attempt_index: int = 1
    total_units: int = 0
    processed_units: int = 0
    bytes_total: int = 0
    bytes_processed: int = 0
    error_code: str | None = None
    error_message: str | None = None
    failure_category: str | None = None
    severity: str | None = None
    retryable: int = 0
    requires_user_action: int = 0
    diagnostic_json: str | None = None
    created_at: str | None = None
    started_at: str | None = None
    finished_at: str | None = None


class JobItemsUpdatedResponse(ResponseContractModel):
    updated_items: int


class JobFailureBucketResponse(ResponseContractModel):
    bucket: str
    status: str
    retryable: bool
    requires_user_action: bool
    severity: str | None = None
    count: int


class JobFailureSummaryResponse(ResponseContractModel):
    job_id: str
    total_failed_items: int
    retryable_items: int
    blocked_items: int
    requires_user_action_items: int
    ignored_items: int
    resolved_items: int
    buckets: list[JobFailureBucketResponse] = Field(default_factory=list)


class JobRetryPlanPreviewResponse(ResponseContractModel):
    source_job_id: str
    status: str
    mode: str
    total_items: int
    retryable_items: int
    blocked_items: int
    ignored_items: int
    retryable_item_ids: list[str] = Field(default_factory=list)
    blocked_item_ids: list[str] = Field(default_factory=list)
    ignored_item_ids: list[str] = Field(default_factory=list)


class EmbeddingVerifyResponse(ResponseContractModel):
    checked_embeddings: int
    missing_vectors: int
    updated_records: int
    restored_records: int


class ScanRequest(IgnoreExtraRequestModel):
    root_id: str
    include_jpegs: bool = True


class ThumbnailBackfillRequest(IgnoreExtraRequestModel):
    root_id: str
    limit: int | None = None
    force: bool = False
    folder_path: str | None = None
    priority_asset_ids: list[str] = Field(default_factory=list)


class EmbeddingBackfillRequest(IgnoreExtraRequestModel):
    root_id: str
    limit: int | None = None
    folder_path: str | None = None
    priority_asset_ids: list[str] = Field(default_factory=list)


class MetadataBackfillRequest(IgnoreExtraRequestModel):
    root_id: str
    limit: int | None = None
    folder_path: str | None = None


class EmbeddingVerifyRequest(IgnoreExtraRequestModel):
    root_id: str | None = None
    folder_path: str | None = None
    limit: int | None = None


class RuntimeJobItemCreateRequest(IgnoreExtraRequestModel):
    stage: str = "default"
    asset_id: str | None = None
    relative_path: str | None = None
    status: str = "pending"
    source: dict[str, Any] | None = None
    total_units: int = 0
    processed_units: int = 0
    bytes_total: int = 0
    bytes_processed: int = 0
    error_code: str | None = None
    error_message: str | None = None
    failure_category: str | None = None
    severity: str | None = None
    retryable: bool = False
    requires_user_action: bool = False
    diagnostic: dict[str, Any] | None = None


class RuntimeJobCreateRequest(IgnoreExtraRequestModel):
    job_kind: str = Field(min_length=1)
    phase: str = "queued"
    root_id: str | None = None
    asset_id: str | None = None
    folder_path: str | None = None
    scope: dict[str, Any] | None = None
    options: dict[str, Any] | None = None
    total_items: int = 0
    items: list[RuntimeJobItemCreateRequest] = Field(default_factory=list)


class RuntimeRetryRequest(IgnoreExtraRequestModel):
    mode: str = "retry_all_retryable"
    item_ids: list[str] | None = None
    force: bool = False
    note: str | None = None


class RuntimeItemActionRequest(IgnoreExtraRequestModel):
    item_ids: list[str] = Field(default_factory=list)
