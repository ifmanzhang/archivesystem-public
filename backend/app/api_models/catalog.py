from __future__ import annotations

from typing import Literal

from pydantic import Field

from ._base import IgnoreExtraRequestModel, RequestContractModel, ResponseContractModel


class TagResponse(ResponseContractModel):
    tag: str
    count: int


class CollectionResponse(ResponseContractModel):
    collection_id: str
    name: str
    count: int | None = None
    created_at: str | None = None


class CollectionItemResponse(ResponseContractModel):
    collection_id: str
    asset_id: str


BulkTagMode = Literal["append", "replace", "remove"]


class BulkActionFailureResponse(ResponseContractModel):
    asset_id: str | None = None
    group_id: str | None = None
    error: str


class BulkTagsRequest(RequestContractModel):
    asset_ids: list[str] = Field(default_factory=list)
    mode: BulkTagMode = "append"
    tags: list[str] = Field(default_factory=list)


class BulkTagsResponse(ResponseContractModel):
    updated_count: int
    failed: list[BulkActionFailureResponse] = Field(default_factory=list)


class BulkCollectionItemsRequest(RequestContractModel):
    asset_ids: list[str] = Field(default_factory=list)


class BulkCollectionItemsResponse(ResponseContractModel):
    collection_id: str
    added_count: int
    skipped_count: int = 0
    failed: list[BulkActionFailureResponse] = Field(default_factory=list)


class CollectionWithItemsRequest(RequestContractModel):
    name: str = Field(min_length=1, max_length=120)
    asset_ids: list[str] = Field(default_factory=list)


class CollectionWithItemsResponse(BulkCollectionItemsResponse):
    collection: CollectionResponse


class MetadataFacetBucketResponse(ResponseContractModel):
    value: str
    count: int


class MetadataFacetsResponse(ResponseContractModel):
    camera_makes: list[MetadataFacetBucketResponse]
    camera_models: list[MetadataFacetBucketResponse]
    lens_models: list[MetadataFacetBucketResponse]
    file_formats: list[MetadataFacetBucketResponse]
    scan_statuses: list[MetadataFacetBucketResponse]
    shot_years: list[MetadataFacetBucketResponse]
    shot_months: list[MetadataFacetBucketResponse]
    shot_days: list[MetadataFacetBucketResponse]


class EmbeddingCoverageResponse(ResponseContractModel):
    model_id: str
    qdrant_collection: str
    indexed_images: int
    total_images: int
    missing_images: int
    coverage_source: str
    verified_at: str | None


class ThumbnailCoverageResponse(ResponseContractModel):
    generated_images: int
    total_images: int
    missing_images: int
    coverage_source: str
    verified_at: str | None


class MetadataCoverageResponse(ResponseContractModel):
    read_images: int
    total_images: int
    missing_images: int
    coverage_source: str
    verified_at: str | None


class TagsRequest(IgnoreExtraRequestModel):
    tags: list[str] = []


class CollectionRequest(IgnoreExtraRequestModel):
    name: str = Field(min_length=1, max_length=120)


class CollectionItemRequest(IgnoreExtraRequestModel):
    asset_id: str
