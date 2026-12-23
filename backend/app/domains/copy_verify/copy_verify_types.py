from __future__ import annotations

from typing import Literal, NotRequired, TypedDict

CopyItemStatus = Literal[
    "pending",
    "copying",
    "verifying",
    "verified",
    "conflict",
    "source_changed",
    "hash_mismatch",
    "read_error",
    "write_error",
    "cancelled",
    "skipped_link",
    "skipped_unsupported",
]


class CopySourceItem(TypedDict, total=False):
    relative_path: str
    source_root_path: str
    source_root_label: str
    source_relative_path: str
    file_name: str
    size_bytes: int
    mtime_ns: int
    status: CopyItemStatus
    error_message: str | None
    bytes_copied: int
    source_hash: str
    destination_hash: str


class CopyVerifyResult(TypedDict, total=False):
    status: CopyItemStatus
    error_message: str | None
    bytes_copied: int
    source_hash: str
    destination_hash: str


class CopySummary(TypedDict):
    processed_files: int
    verified_files: int
    conflict_files: int
    skipped_files: int
    failed_files: int
    critical_failures: int
    copied_bytes: int

