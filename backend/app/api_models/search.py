from __future__ import annotations

from pydantic import Field

from ._base import IgnoreExtraRequestModel


class SearchTextRequest(IgnoreExtraRequestModel):
    query: str = Field(min_length=1)
    limit: int = 40
    min_score: float | None = None
    media_types: list[str] = Field(default_factory=list)
    root_id: str | None = None
    folder_path: str | None = None


class SearchSimilarRequest(IgnoreExtraRequestModel):
    asset_id: str
    limit: int = 40
    min_score: float | None = None
    media_types: list[str] = Field(default_factory=list)
    root_id: str | None = None
    folder_path: str | None = None
