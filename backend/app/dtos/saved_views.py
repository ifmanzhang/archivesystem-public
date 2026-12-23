from __future__ import annotations

from typing import Any, Literal, NotRequired, TypedDict


SavedViewKind = Literal["saved_search", "smart_view"]
SavedViewSortDir = Literal["asc", "desc"]
QuickViewId = Literal[
    "recent_imports",
    "missing_thumbnails",
    "missing_exif",
    "missing_vectors",
    "missing_files",
]


class SavedViewDto(TypedDict):
    saved_view_id: str
    name: str
    kind: SavedViewKind
    query_json: dict[str, Any]
    sort_by: str
    sort_dir: SavedViewSortDir
    created_at: str
    updated_at: str


class SavedViewCreateDto(TypedDict, total=False):
    name: str
    kind: SavedViewKind
    query_json: dict[str, Any]
    sort_by: str
    sort_dir: SavedViewSortDir


class SavedViewUpdateDto(TypedDict, total=False):
    name: NotRequired[str]
    kind: NotRequired[SavedViewKind]
    query_json: NotRequired[dict[str, Any]]
    sort_by: NotRequired[str]
    sort_dir: NotRequired[SavedViewSortDir]


class QuickViewDto(TypedDict):
    quick_view_id: QuickViewId
    name: str
    description: str
    sort_by: str
    sort_dir: SavedViewSortDir


class SavedViewsListDto(TypedDict):
    items: list[SavedViewDto]
    quick_views: list[QuickViewDto]


class QuickViewScopeDto(TypedDict):
    clauses: list[str]
    params: list[Any]
    joins: str
    normalized_media_types: list[str]
    sort_by: str
    sort_dir: SavedViewSortDir


class ListingViewResolutionDto(TypedDict, total=False):
    params: dict[str, Any]
    saved_view: NotRequired[SavedViewDto]
    quick_view: NotRequired[QuickViewDto]
    scope: NotRequired[QuickViewScopeDto]
