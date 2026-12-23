from __future__ import annotations

from typing import NotRequired, TypedDict


class RelinkStatsDto(TypedDict, total=False):
    restored: int
    missing: int
    needs_verify: int
    conflicts: int
    total: int


class MissingRelinkAsset(TypedDict, total=False):
    asset_id: str
    relative_path: str
    size_bytes: int
    mtime_ns: int
    file_format: str
    content_signature: str | None


class RelinkCandidateDto(TypedDict, total=False):
    candidate_id: str
    root_id: str
    asset_id: str
    old_relative_path: str
    new_relative_path: str
    match_method: str
    confidence: str
    status: str
    size_bytes: int
    mtime_ns: int
    hash_algorithm: str | None
    hash_value: str | None
    root_name: NotRequired[str]
    asset_size_bytes: NotRequired[int]
    file_format: NotRequired[str]


class RelinkScanResult(TypedDict, total=False):
    created_candidates: int
    conflicts: int
    checked_assets: int
    checked_files: int


class RelinkLocatedRootResult(TypedDict, total=False):
    root_id: str
    root_path: str
    sidecar_path: str
    display_name: str
    status: str
    relink_stats: RelinkStatsDto
