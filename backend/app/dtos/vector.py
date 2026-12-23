from __future__ import annotations

from typing import Any, NotRequired, TypedDict


class VectorPayload(TypedDict, total=False):
    asset_id: str
    segment_id: NotRequired[str | None]
    model_id: str
    media_type: str
    segment_type: NotRequired[str]
    root_id: NotRequired[str]
    relative_path: NotRequired[str]
    created_at: str


class VectorPoint(TypedDict, total=False):
    embedding_id: str
    vector: list[float]
    payload: VectorPayload


class VectorSnapshotPoint(TypedDict, total=False):
    id: str
    vector: list[float]
    payload: VectorPayload


class VectorSearchFilter(TypedDict, total=False):
    media_type: str | list[str]
    root_id: str | list[str]
    asset_id: str | list[str]
    segment_type: str | list[str]


class VectorSearchRequest(TypedDict, total=False):
    vector: list[float]
    limit: int
    score_threshold: float | None
    payload_filter: VectorSearchFilter | None


class VectorSearchResult(TypedDict, total=False):
    embedding_id: str
    score: float
    payload: VectorPayload


class VectorCollectionInfo(TypedDict, total=False):
    name: str
    points_count: int | None


class VectorStoreResponse(TypedDict, total=False):
    result: Any
    status: str
    time: float
