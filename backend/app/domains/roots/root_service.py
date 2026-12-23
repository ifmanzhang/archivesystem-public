from __future__ import annotations

import sqlite3
import threading
from typing import Any, Callable

from backend.app.core.config import Settings
from backend.app.dtos.root import DirectoryListingDto, DirectoryPickDto, RootAvailabilityDto, RootRecordDto, RootRemoveResultDto, RootTreeItem
from backend.app.domains.roots.root_directory_service import list_directories as _list_directories
from backend.app.domains.roots.root_directory_service import pick_directory as _pick_directory
from backend.app.domains.roots.root_lifecycle_service import add_root as _add_root
from backend.app.domains.roots.root_lifecycle_service import list_roots as _list_roots
from backend.app.domains.roots.root_lifecycle_service import refresh_root_availability as _refresh_root_availability
from backend.app.domains.roots.root_lifecycle_service import remove_root as _remove_root
from backend.app.domains.roots.root_tree_service import RootTreeCache, RootTreeMediaCache
from backend.app.domains.roots.root_tree_service import ensure_asset_folder_index as _ensure_asset_folder_index
from backend.app.domains.roots.root_tree_service import list_root_tree as _list_root_tree
from backend.app.infrastructure.sqlite.database import connect_database
from backend.app.infrastructure.vector_store import InMemoryVectorStore, QdrantVectorStore


class RootService:
    def __init__(
        self,
        *,
        settings: Settings,
        lock: threading.RLock,
        require_conn: Callable[[], sqlite3.Connection],
        vector_store: InMemoryVectorStore | QdrantVectorStore,
        root_tree_cache: RootTreeCache,
        root_tree_media_cache: RootTreeMediaCache,
    ):
        self.settings = settings
        self._lock = lock
        self.require_conn = require_conn
        self.vector_store = vector_store
        self._root_tree_cache = root_tree_cache
        self._root_tree_media_cache = root_tree_media_cache

    def add_root(self, path: str) -> RootRecordDto:
        return _add_root(settings=self.settings, lock=self._lock, require_conn=self.require_conn, path=path)

    def list_roots(self) -> list[RootRecordDto]:
        return _list_roots(require_conn=self.require_conn)

    def list_root_tree(self, media_types: list[str] | None = None) -> list[RootTreeItem]:
        def ensure_index_with_dedicated_connection(_conn, root_id: str, signature: tuple[int, str | None]) -> None:
            index_conn = connect_database(self.settings.db_path)
            try:
                self.ensure_asset_folder_index(index_conn, root_id, signature)
            finally:
                index_conn.close()

        with self._lock:
            return _list_root_tree(
                require_conn=self.require_conn,
                root_tree_cache=self._root_tree_cache,
                root_tree_media_cache=self._root_tree_media_cache,
                ensure_asset_folder_index_func=ensure_index_with_dedicated_connection,
                media_types=media_types,
            )

    def ensure_asset_folder_index(self, conn, root_id: str, signature: tuple[int, str | None]) -> None:
        _ensure_asset_folder_index(
            conn,
            root_id,
            signature,
            root_tree_cache=self._root_tree_cache,
            root_tree_media_cache=self._root_tree_media_cache,
        )

    def refresh_root_availability(self) -> RootAvailabilityDto:
        return _refresh_root_availability(lock=self._lock, require_conn=self.require_conn)

    def remove_root(self, root_id: str, purge_generated: bool = False) -> RootRemoveResultDto:
        return _remove_root(
            settings=self.settings,
            lock=self._lock,
            require_conn=self.require_conn,
            vector_store=self.vector_store,
            root_id=root_id,
            purge_generated=purge_generated,
        )

    def list_directories(self, path: str | None = None) -> DirectoryListingDto:
        return _list_directories(require_conn=self.require_conn, path=path)

    def pick_directory(self, initial_path: str | None = None) -> DirectoryPickDto:
        return _pick_directory(require_conn=self.require_conn, initial_path=initial_path)

