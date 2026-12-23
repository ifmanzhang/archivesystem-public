from __future__ import annotations

from pydantic import Field

from ._base import IgnoreExtraRequestModel, ResponseContractModel


class ImportPreflightPlanRequest(IgnoreExtraRequestModel):
    root_path: str = Field(min_length=1)
    media_types: list[str] | None = None
    include_jpegs: bool = False
    dedupe_strategy: str = "fast"


class ImportPreflightExecuteRequest(IgnoreExtraRequestModel):
    plan_id: str = Field(min_length=1)
    plan_hash: str = Field(min_length=1)
    update_changed_files: bool


class ImportPreflightItemSampleResponse(ResponseContractModel):
    item_id: str
    category: str
    source_relative_path: str
    target_relative_path: str
    absolute_path: str
    file_name: str
    size_bytes: int
    media_type: str | None = None
    file_format: str | None = None
    reason: str | None = None
    match_asset_id: str | None = None
    match_root_id: str | None = None
    match_root_name: str | None = None
    match_relative_path: str | None = None


class ImportPreflightGroupResponse(ResponseContractModel):
    category: str
    label: str
    items: int
    bytes: int
    will_import: bool
    requires_decision: bool
    samples: list[ImportPreflightItemSampleResponse] = Field(default_factory=list)


class ImportPreflightPlanResponse(ResponseContractModel):
    plan_id: str
    plan_hash: str
    status: str
    root_path: str
    target_root_id: str | None = None
    target_root_path: str | None = None
    media_types: list[str] = Field(default_factory=list)
    include_jpegs: bool
    dedupe_strategy: str
    expires_at: str
    created_at: str
    totals: dict[str, int] = Field(default_factory=dict)
    groups: list[ImportPreflightGroupResponse] = Field(default_factory=list)
    can_execute: bool
    error_message: str | None = None


class ImportPreflightExecuteResponse(ResponseContractModel):
    queued: bool
    root_id: str | None = None
    job_id: str | None = None
    plan_id: str
    plan_hash: str
    status: str
    imported_files: int
    skipped_files: int
    updated_files: int
    message: str
