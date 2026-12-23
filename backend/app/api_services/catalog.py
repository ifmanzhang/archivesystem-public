from __future__ import annotations

from typing import Any, Callable

from backend.app.core.config import Settings
from backend.app.maintenance.coverage import embedding_coverage as coverage_embedding
from backend.app.maintenance.coverage import metadata_coverage as coverage_metadata
from backend.app.maintenance.coverage import thumbnail_coverage as coverage_thumbnail
from ..domains.assets.asset_listing import metadata_facets as asset_listing_metadata_facets
from ..dtos.asset import MetadataFacets
from ..dtos.coverage import EmbeddingCoverageDto, MetadataCoverageDto, ThumbnailCoverageDto
from ..dtos.storage import VerifyEmbeddingStatusResult


class CatalogApiService:
    def __init__(
        self,
        *,
        settings: Settings,
        read_conn: Callable[[], Any],
        embedder: Any,
        thumbnail_artifact_is_readable: Callable[[Any], bool],
        verify_embedding_status: Callable[..., VerifyEmbeddingStatusResult],
    ) -> None:
        self.settings = settings
        self._read_conn = read_conn
        self.embedder = embedder
        self.thumbnail_artifact_is_readable = thumbnail_artifact_is_readable
        self.verify_embedding_status = verify_embedding_status

    def metadata_facets(
        self,
        *,
        root_id: str | None = None,
        folder_path: str | None = None,
        media_types: list[str] | None = None,
    ) -> MetadataFacets:
        conn = self._read_conn()
        try:
            return asset_listing_metadata_facets(
                conn,
                root_id=root_id,
                folder_path=folder_path,
                media_types=media_types,
            )
        finally:
            conn.close()

    def embedding_coverage(
        self,
        *,
        verify: bool = False,
        root_id: str | None = None,
        folder_path: str | None = None,
        media_types: list[str] | None = None,
        **filters: Any,
    ) -> EmbeddingCoverageDto:
        return coverage_embedding(
            self.settings,
            model_id=self.embedder.model_id,
            qdrant_collection=self.settings.qdrant_collection,
            verify_embeddings=self.verify_embedding_status,
            verify=verify,
            root_id=root_id,
            folder_path=folder_path,
            media_types=media_types,
            **filters,
        )

    def thumbnail_coverage(
        self,
        *,
        root_id: str | None = None,
        folder_path: str | None = None,
        media_types: list[str] | None = None,
        verify: bool = False,
        **filters: Any,
    ) -> ThumbnailCoverageDto:
        return coverage_thumbnail(
            self.settings,
            model_id=self.embedder.model_id,
            qdrant_collection=self.settings.qdrant_collection,
            thumbnail_artifact_is_readable=self.thumbnail_artifact_is_readable,
            root_id=root_id,
            folder_path=folder_path,
            media_types=media_types,
            verify=verify,
            **filters,
        )

    def metadata_coverage(
        self,
        *,
        root_id: str | None = None,
        folder_path: str | None = None,
        media_types: list[str] | None = None,
        **filters: Any,
    ) -> MetadataCoverageDto:
        return coverage_metadata(
            self.settings,
            root_id=root_id,
            folder_path=folder_path,
            media_types=media_types,
            **filters,
        )


