from __future__ import annotations

from typing import NotRequired, TypedDict


class CopyJobPayload(TypedDict, total=False):
    job_id: str
    status: str
    source_root_path: str
    destination_root_path: str
    source_roots: list[dict[str, str]]
    destination_roots: list[dict[str, str]]
    algorithm: str
    total_files: int
    processed_files: int
    verified_files: int
    failed_files: int
    error_message: NotRequired[str | None]
