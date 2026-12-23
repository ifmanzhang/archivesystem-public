from __future__ import annotations

from pydantic import Field

from ._base import IgnoreExtraRequestModel, ResponseContractModel


class RootRequest(IgnoreExtraRequestModel):
    path: str = Field(min_length=1)


class RootLocateRequest(IgnoreExtraRequestModel):
    path: str = Field(min_length=1)
    auto_update_children: bool = True


class DirectoryPickRequest(IgnoreExtraRequestModel):
    initial_path: str | None = None


class RelinkScanRequest(IgnoreExtraRequestModel):
    root_id: str
    search_path: str = Field(min_length=1)
    folder_path: str | None = None


class RelinkHashRequest(IgnoreExtraRequestModel):
    root_id: str
    search_path: str = Field(min_length=1)
    folder_path: str | None = None
    algorithm: str = "xxhash64"


class LibraryRootResponse(ResponseContractModel):
    root_id: str
    display_name: str
    root_path: str
    sidecar_path: str
    status: str
    previous_root_path: str | None = None
    last_seen_at: str | None = None
    offline_since: str | None = None
    created_at: str | None = None


class RelinkStatsResponse(ResponseContractModel):
    restored: int
    missing: int
    needs_verify: int
    conflicts: int
    total: int


class LocateRootResponse(LibraryRootResponse):
    relink_stats: RelinkStatsResponse


class DirectoryTreeNodeResponse(ResponseContractModel):
    name: str
    path: str
    asset_count: int
    children: list["DirectoryTreeNodeResponse"] = Field(default_factory=list)


class LibraryRootTreeResponse(LibraryRootResponse):
    asset_count: int
    file_status_counts: dict[str, int] | None = None
    tree: DirectoryTreeNodeResponse


class RootRemovalResponse(ResponseContractModel):
    root_id: str
    removed: bool
    purged: bool | None = None
    deleted_embeddings: int | None = None
    deleted_artifacts: int | None = None


class RelinkCandidateResponse(ResponseContractModel):
    candidate_id: str
    root_id: str
    asset_id: str
    old_relative_path: str
    new_relative_path: str
    match_method: str
    confidence: str
    status: str
    size_bytes: int | None = None
    mtime_ns: int | None = None
    hash_algorithm: str | None = None
    hash_value: str | None = None
    created_at: str | None = None
    resolved_at: str | None = None
    file_format: str | None = None
    asset_size_bytes: int | None = None
    root_name: str | None = None


class RelinkScanResponse(ResponseContractModel):
    created_candidates: int
    conflicts: int
    checked_assets: int


class RelinkHashScanResponse(RelinkScanResponse):
    checked_files: int


class DirectoryListingResponse(ResponseContractModel):
    path: str | None = None
    parent: str | None = None
    roots: list[str] = Field(default_factory=list)
    directories: list[dict[str, str]] = Field(default_factory=list)


class DirectoryPickResponse(ResponseContractModel):
    path: str | None = None
