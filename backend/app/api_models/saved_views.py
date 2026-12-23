from __future__ import annotations

from typing import Any

from pydantic import Field

from ._base import IgnoreExtraRequestModel, ResponseContractModel


class SavedViewCreateRequest(IgnoreExtraRequestModel):
    name: str = Field(min_length=1, max_length=120)
    kind: str = "saved_search"
    query_json: dict[str, Any] = Field(default_factory=dict)
    sort_by: str = "updated_at"
    sort_dir: str = "desc"


class SavedViewUpdateRequest(IgnoreExtraRequestModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    kind: str | None = None
    query_json: dict[str, Any] | None = None
    sort_by: str | None = None
    sort_dir: str | None = None


class SavedViewResponse(ResponseContractModel):
    saved_view_id: str
    name: str
    kind: str
    query_json: dict[str, Any]
    sort_by: str
    sort_dir: str
    created_at: str
    updated_at: str


class QuickViewResponse(ResponseContractModel):
    quick_view_id: str
    name: str
    description: str
    sort_by: str
    sort_dir: str


class SavedViewsListResponse(ResponseContractModel):
    items: list[SavedViewResponse]
    quick_views: list[QuickViewResponse]
