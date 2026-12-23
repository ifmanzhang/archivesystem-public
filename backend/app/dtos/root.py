from __future__ import annotations

from typing import Any, NotRequired, TypedDict


class FolderFacetCounts(TypedDict, total=False):
    all: dict[str, int]
    image: dict[str, int]
    video: dict[str, int]


class FolderStatsDto(TypedDict, total=False):
    asset_count: int
    image_count: int
    video_count: int
    formats: FolderFacetCounts
    camera_makes: FolderFacetCounts
    camera_models: FolderFacetCounts
    lens_models: FolderFacetCounts
    shot_years: FolderFacetCounts
    shot_months: FolderFacetCounts
    shot_days: FolderFacetCounts


class FolderNode(TypedDict, total=False):
    name: str
    path: str
    asset_count: int
    children: list["FolderNode"]


class RootTreeItem(TypedDict, total=False):
    root_id: str
    display_name: str
    status: str
    asset_count: int
    tree: FolderNode
    file_status_counts: dict[str, int]


class RootRecordDto(TypedDict, total=False):
    root_id: str
    display_name: str
    root_path: str
    sidecar_path: str
    status: str
    previous_root_path: NotRequired[str | None]
    last_seen_at: NotRequired[str | None]
    offline_since: NotRequired[str | None]
    created_at: str


class RootRepositoryRow(RootRecordDto, total=False):
    pass


class RootPathRow(TypedDict, total=False):
    root_id: str
    root_path: str
    status: str


class RootFolderRow(TypedDict, total=False):
    folder_path: str
    name: str
    parent_path: str | None
    asset_count: int


class RootFolderIndexStateRow(TypedDict, total=False):
    asset_count: int
    max_asset_updated_at: str | None


class RootAssetFolderIndexRow(TypedDict, total=False):
    relative_path: str
    media_type: str
    file_format: str | None
    camera_make: str | None
    camera_model: str | None
    lens_model: str | None
    shot_at: str | None


class RootAvailabilityDto(TypedDict, total=False):
    active_roots: int
    offline_roots: int


class RootRemoveResultDto(TypedDict, total=False):
    root_id: str
    removed: bool
    purged: bool
    deleted_embeddings: NotRequired[int]
    deleted_artifacts: NotRequired[int]


class DirectoryItemDto(TypedDict):
    name: str
    path: str


class DirectoryListingDto(TypedDict):
    path: str | None
    parent: str | None
    roots: list[str]
    directories: list[DirectoryItemDto]


class DirectoryPickDto(TypedDict):
    path: str | None


RootTreeCacheValue = tuple[tuple[int, str | None], FolderNode]
RootTreeMediaCacheValue = tuple[tuple[int, str | None], FolderNode]
