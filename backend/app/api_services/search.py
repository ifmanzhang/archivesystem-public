from __future__ import annotations

from typing import Any, Callable

from backend.app.core.config import Settings
from ..domains.assets.asset_service import AssetService
from ..domains.assets.search_service import search_similar as search_service_similar
from ..domains.assets.search_service import search_text as search_service_text
from ..dtos.asset import AssetPublic


class SearchApiService:
    def __init__(
        self,
        *,
        settings: Settings,
        vector_store: Any,
        embedder: Any,
        release_embedder: Callable[[], None],
        read_conn: Callable[[], Any],
        asset_service: AssetService,
    ) -> None:
        self.settings = settings
        self.vector_store = vector_store
        self.embedder = embedder
        self.release_embedder = release_embedder
        self._read_conn = read_conn
        self.asset_service = asset_service

    def search_text(
        self,
        query: str,
        limit: int = 40,
        min_score: float | None = None,
        media_types: list[str] | None = None,
        *,
        root_id: str | None = None,
        folder_path: str | None = None,
    ) -> list[AssetPublic]:
        conn = self._read_conn()
        try:
            return search_service_text(
                settings=self.settings,
                vector_store=self.vector_store,
                embedder=self.embedder,
                release_embedder=self.release_embedder,
                conn=conn,
                public_asset=lambda row: self.asset_service.public_asset(row, conn=conn),
                query=query,
                limit=limit,
                min_score=min_score,
                media_types=media_types,
                root_id=root_id,
                folder_path=folder_path,
            )
        finally:
            conn.close()

    def search_similar(
        self,
        asset_id: str,
        limit: int = 40,
        min_score: float | None = None,
        media_types: list[str] | None = None,
        *,
        root_id: str | None = None,
        folder_path: str | None = None,
    ) -> list[AssetPublic]:
        conn = self._read_conn()
        try:
            return search_service_similar(
                settings=self.settings,
                vector_store=self.vector_store,
                conn=conn,
                public_asset=lambda row: self.asset_service.public_asset(row, conn=conn),
                asset_id=asset_id,
                limit=limit,
                min_score=min_score,
                media_types=media_types,
                root_id=root_id,
                folder_path=folder_path,
            )
        finally:
            conn.close()


