from __future__ import annotations

import threading
from typing import Any, Callable

from backend.app.core.config import Settings
from ..domains.assets.asset_listing_query import AssetListQuery
from ..domains.assets.adjustments import copy_asset_adjustments as asset_adjustments_copy
from ..domains.assets.asset_listing import list_assets as asset_listing_list_assets
from ..domains.assets.asset_service import AssetService
from ..domains.assets.catalog_service import (
    add_to_collection as catalog_add_to_collection,
    bulk_add_to_collection as catalog_bulk_add_to_collection,
    bulk_update_asset_tags as catalog_bulk_update_asset_tags,
    create_collection as catalog_create_collection,
    create_collection_with_items as catalog_create_collection_with_items,
    list_collections as catalog_list_collections,
    list_tags as catalog_list_tags,
)
from ..dtos.asset import (
    AdjustmentBatchResult,
    AssetAdjustmentRecord,
    AssetListResult,
    AssetPublic,
    CatalogCollection,
    CatalogTag,
    CollectionItemResult,
    ImageAdjustmentParams,
    PreviewResultDto,
)


class AssetApiService:
    def __init__(
        self,
        *,
        settings: Settings,
        lock: threading.RLock,
        require_conn: Callable[[], Any],
        read_conn: Callable[[], Any],
        asset_service: AssetService,
        embedder: Any,
    ) -> None:
        self.settings = settings
        self._lock = lock
        self.require_conn = require_conn
        self._read_conn = read_conn
        self.asset_service = asset_service
        self.embedder = embedder

    def list_assets(self, query: AssetListQuery) -> AssetListResult:
        conn = self._read_conn()
        try:
            return asset_listing_list_assets(
                conn,
                query,
                model_id=self.embedder.model_id,
                qdrant_collection=self.settings.qdrant_collection,
                public_asset=lambda row: self.asset_service.public_asset(row, conn=conn),
            )
        finally:
            conn.close()

    def get_asset(self, asset_id: str) -> AssetPublic:
        return self.asset_service.get_asset(asset_id)

    def read_thumbnail(self, asset_id: str) -> bytes | None:
        return self.asset_service.read_thumbnail(asset_id)

    def preview_file(self, asset_id: str):
        return self.asset_service.preview_file(asset_id)

    def ensure_full_preview(self, asset_id: str, *, mode: str = "best") -> PreviewResultDto:
        return self.asset_service.ensure_full_preview(asset_id, mode=mode)

    def get_adjustments(self, asset_id: str) -> AssetAdjustmentRecord:
        return self.asset_service.get_adjustments(asset_id)

    def save_adjustments(self, asset_id: str, adjustments: ImageAdjustmentParams) -> AssetAdjustmentRecord:
        return self.asset_service.save_adjustments(asset_id, adjustments)

    def reset_adjustments(self, asset_id: str) -> AssetAdjustmentRecord:
        return self.asset_service.reset_adjustments(asset_id)

    def render_adjusted_preview(self, asset_id: str, adjustments: ImageAdjustmentParams | None = None) -> PreviewResultDto:
        return self.asset_service.render_adjusted_preview(asset_id, adjustments)

    def adjusted_preview_file(self, asset_id: str):
        return self.asset_service.adjusted_preview_file(asset_id)

    def copy_adjustments(self, asset_id: str, target_asset_ids: list[str]) -> AdjustmentBatchResult:
        with self._lock:
            return asset_adjustments_copy(self.settings, self.require_conn(), asset_id, target_asset_ids)

    def set_tags(self, asset_id: str, tags: list[str]) -> AssetPublic:
        return self.asset_service.set_tags(asset_id, tags)

    def bulk_update_tags(self, asset_ids: list[str], tags: list[str], *, mode: str = "append") -> dict[str, Any]:
        with self._lock:
            conn = self.require_conn()
            result = catalog_bulk_update_asset_tags(conn, asset_ids, tags, mode=mode)
            conn.commit()
            return result

    def list_tags(self) -> list[CatalogTag]:
        conn = self._read_conn()
        try:
            return catalog_list_tags(conn)
        finally:
            conn.close()

    def list_collections(self) -> list[CatalogCollection]:
        conn = self._read_conn()
        try:
            return catalog_list_collections(conn)
        finally:
            conn.close()

    def create_collection(self, name: str) -> CatalogCollection:
        with self._lock:
            conn = self.require_conn()
            collection = catalog_create_collection(conn, name)
            conn.commit()
            return collection

    def add_to_collection(self, collection_id: str, asset_id: str) -> CollectionItemResult:
        with self._lock:
            conn = self.require_conn()
            item = catalog_add_to_collection(conn, collection_id, asset_id)
            conn.commit()
            return item

    def bulk_add_to_collection(self, collection_id: str, asset_ids: list[str]) -> dict[str, Any]:
        with self._lock:
            conn = self.require_conn()
            result = catalog_bulk_add_to_collection(conn, collection_id, asset_ids)
            conn.commit()
            return result

    def create_collection_with_items(self, name: str, asset_ids: list[str]) -> dict[str, Any]:
        with self._lock:
            conn = self.require_conn()
            result = catalog_create_collection_with_items(conn, name, asset_ids)
            conn.commit()
            return result
