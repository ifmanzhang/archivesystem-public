from __future__ import annotations

from pathlib import Path

from .domains.assets.asset_listing_query import AssetListQuery
from .dtos.asset import (
    AssetListResult,
    AssetPublic,
    CatalogCollection,
    CatalogTag,
    CollectionItemResult,
    MetadataFacets,
    PreviewResultDto,
)
from .dtos.coverage import EmbeddingCoverageDto, MetadataCoverageDto, ThumbnailCoverageDto


class ArchiveServiceAssetsFacadeMixin:
    def list_assets(self, query: AssetListQuery) -> AssetListResult:
        return self._asset_api_service().list_assets(query)

    def metadata_facets(self, **kwargs) -> MetadataFacets:
        return self._catalog_api_service().metadata_facets(**kwargs)

    def embedding_coverage(self, **kwargs) -> EmbeddingCoverageDto:
        return self._catalog_api_service().embedding_coverage(**kwargs)

    def thumbnail_coverage(self, **kwargs) -> ThumbnailCoverageDto:
        return self._catalog_api_service().thumbnail_coverage(**kwargs)

    def metadata_coverage(self, **kwargs) -> MetadataCoverageDto:
        return self._catalog_api_service().metadata_coverage(**kwargs)

    def get_asset(self, asset_id: str) -> AssetPublic:
        return self._asset_service().get_asset(asset_id)

    def read_thumbnail(self, asset_id: str) -> bytes | None:
        return self._asset_service().read_thumbnail(asset_id)

    def _thumbnail_artifact_is_readable(self, row) -> bool:
        return self._asset_service().thumbnail_artifact_is_readable(row)

    def _artifact_path(self, row) -> Path:
        return self._asset_service().artifact_path(row)

    def _thumbnail_file_is_valid(self, path: Path) -> bool:
        return self._asset_service().thumbnail_file_is_valid(path)

    def _delete_invalid_thumbnail_artifacts(self, root_id: str, *, folder_path: str | None = None) -> int:
        return self._asset_service().delete_invalid_thumbnail_artifacts(root_id, folder_path=folder_path)

    def _delete_thumbnail_artifacts(self, root_id: str, *, folder_path: str | None = None) -> int:
        return self._asset_service().delete_thumbnail_artifacts(root_id, folder_path=folder_path)

    def preview_file(self, asset_id: str) -> tuple[Path, str] | None:
        return self._asset_service().preview_file(asset_id)

    def ensure_full_preview(self, asset_id: str, *, mode: str = "best") -> PreviewResultDto:
        return self._asset_service().ensure_full_preview(asset_id, mode=mode)

    def set_tags(self, asset_id: str, tags: list[str]) -> AssetPublic:
        return self._asset_service().set_tags(asset_id, tags)

    def list_tags(self) -> list[CatalogTag]:
        return self._asset_api_service().list_tags()

    def list_collections(self) -> list[CatalogCollection]:
        return self._asset_api_service().list_collections()

    def create_collection(self, name: str) -> CatalogCollection:
        return self._asset_api_service().create_collection(name)

    def add_to_collection(self, collection_id: str, asset_id: str) -> CollectionItemResult:
        return self._asset_api_service().add_to_collection(collection_id, asset_id)

    def search_text(
        self,
        query: str,
        limit: int = 40,
        min_score: float | None = None,
        media_types: list[str] | None = None,
        **kwargs,
    ) -> list[AssetPublic]:
        return self._search_api_service().search_text(query, limit, min_score, media_types, **kwargs)

    def search_similar(
        self,
        asset_id: str,
        limit: int = 40,
        min_score: float | None = None,
        media_types: list[str] | None = None,
        **kwargs,
    ) -> list[AssetPublic]:
        return self._search_api_service().search_similar(asset_id, limit, min_score, media_types, **kwargs)

    def _public_asset(self, row) -> AssetPublic:
        return self._asset_service().public_asset(row)

    def _embedding_status(self, asset_id: str, content_signature: str) -> str:
        return self._asset_service().embedding_status(asset_id, content_signature)

    def _video_embedding_status(self, asset_id: str) -> str:
        return self._asset_service().video_embedding_status(asset_id)
