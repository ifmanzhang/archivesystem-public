from __future__ import annotations

from typing import NotRequired, TypedDict


class CoverageSnapshotDto(TypedDict, total=False):
    snapshot_id: str
    root_id: str | None
    folder_path: str
    media_types: str
    model_id: str
    qdrant_collection: str
    total_count: int
    thumbnail_fast: int
    thumbnail_verified: int | None
    embedding_fast: int
    embedding_verified: int | None
    verified_at: str | None
    stale_reason: str | None
    updated_at: str


class EmbeddingCoverageDto(TypedDict, total=False):
    model_id: str
    qdrant_collection: str
    indexed_images: int
    total_images: int
    missing_images: int
    coverage_source: str
    verified_at: str | None


class ThumbnailCoverageDto(TypedDict, total=False):
    generated_images: int
    total_images: int
    missing_images: int
    coverage_source: str
    verified_at: str | None


class MetadataCoverageDto(TypedDict, total=False):
    read_images: int
    total_images: int
    missing_images: int
    coverage_source: str
    verified_at: str | None


class CountConsistencyReport(TypedDict, total=False):
    root_id: str | None
    folder_path: str | None
    asset_listing_total: int
    folder_tree_total: int
    thumbnail_generated: int
    embedding_indexed: int
    storage_thumbnail_files: int
    storage_embedding_points: int
    stale_reasons: NotRequired[list[str]]


class ConsistencyInvalidationRule(TypedDict):
    event: str
    coverage: str
    folder_stats: str
    storage_summary: str
    stale_reason_prefix: str
