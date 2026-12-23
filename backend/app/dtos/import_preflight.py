from __future__ import annotations

from typing import NotRequired, TypedDict


class ImportPreflightItemSampleDto(TypedDict, total=False):
    item_id: str
    category: str
    source_relative_path: str
    target_relative_path: str
    absolute_path: str
    file_name: str
    size_bytes: int
    media_type: str | None
    file_format: str | None
    reason: str | None
    match_asset_id: str | None
    match_root_id: str | None
    match_root_name: str | None
    match_relative_path: str | None


class ImportPreflightGroupDto(TypedDict, total=False):
    category: str
    label: str
    items: int
    bytes: int
    will_import: bool
    requires_decision: bool
    samples: list[ImportPreflightItemSampleDto]


class ImportPreflightPlanDto(TypedDict, total=False):
    plan_id: str
    plan_hash: str
    status: str
    root_path: str
    target_root_id: str | None
    target_root_path: str | None
    media_types: list[str]
    include_jpegs: bool
    dedupe_strategy: str
    expires_at: str
    created_at: str
    totals: dict[str, int]
    groups: list[ImportPreflightGroupDto]
    can_execute: bool
    error_message: NotRequired[str | None]


class ImportPreflightExecuteDto(TypedDict, total=False):
    queued: bool
    root_id: str | None
    job_id: str | None
    plan_id: str
    plan_hash: str
    status: str
    imported_files: int
    skipped_files: int
    updated_files: int
    message: str

