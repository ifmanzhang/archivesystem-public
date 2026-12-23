from __future__ import annotations

from pydantic import Field

from ._base import IgnoreExtraRequestModel, ResponseContractModel


class CopyJobRequest(IgnoreExtraRequestModel):
    source_path: str | None = Field(default=None, min_length=1)
    destination_path: str | None = Field(default=None, min_length=1)
    source_paths: list[str] | None = None
    destination_paths: list[str] | None = None
    algorithm: str = "xxhash64"
    copy_concurrency: int = 1
    verify_concurrency: int = 1


class CopyJobRootResponse(ResponseContractModel):
    path: str
    label: str


class CopyJobItemResponse(ResponseContractModel):
    item_id: str
    job_id: str
    relative_path: str
    source_root_path: str | None = None
    source_root_label: str | None = None
    source_relative_path: str | None = None
    file_name: str
    size_bytes: int
    source_hash: str | None = None
    destination_hash: str | None = None
    status: str
    error_message: str | None = None
    bytes_copied: int
    started_at: str | None = None
    finished_at: str | None = None


class CopyJobResponse(ResponseContractModel):
    job_id: str
    status: str
    source_root_path: str | None
    source_root_label: str
    source_roots: list[CopyJobRootResponse]
    destination_root_path: str | None
    destination_root_label: str
    destination_roots: list[CopyJobRootResponse]
    algorithm: str
    copy_concurrency: int
    verify_concurrency: int
    total_files: int
    total_bytes: int
    processed_files: int
    verified_files: int
    conflict_files: int
    skipped_files: int
    failed_files: int
    critical_failures: int
    copied_bytes: int
    error_message: str | None
    report_name: str | None
    created_at: str
    started_at: str | None
    finished_at: str | None


class CopyJobDetailResponse(CopyJobResponse):
    items: list[CopyJobItemResponse]
