from __future__ import annotations

import sqlite3
import threading
from typing import Any, Callable

from backend.app.core.config import Settings
from .dtos.storage import (
    CompactJobHistoryResult,
    LegacyVideoProxyCleanupResult,
    StorageMaintenanceResult,
    VerifyEmbeddingStatusResult,
)
from .domains.storage.storage_maintenance import (
    cleanup_legacy_video_proxies as cleanup_legacy_video_proxies_for_settings,
    compact_job_history as compact_job_history_records,
    run_storage_maintenance as run_storage_maintenance_tasks,
)
from .infrastructure.sqlite.transactions import transaction


class MaintenanceService:
    def __init__(
        self,
        *,
        settings: Settings,
        lock: threading.RLock,
        require_conn: Callable[[], sqlite3.Connection],
        vector_store,
        embedder,
        cleanup_temp_video_proxies: Callable[[], int],
    ):
        self.settings = settings
        self._lock = lock
        self.require_conn = require_conn
        self.vector_store = vector_store
        self.embedder = embedder
        self.cleanup_temp_video_proxies = cleanup_temp_video_proxies

    def verify_embedding_status(
        self,
        *,
        root_id: str | None = None,
        folder_path: str | None = None,
        limit: int | None = None,
    ) -> VerifyEmbeddingStatusResult:
        with self._lock:
            return self._verify_embedding_status(root_id=root_id, folder_path=folder_path, limit=limit)

    def _verify_embedding_status(
        self,
        *,
        root_id: str | None = None,
        folder_path: str | None = None,
        limit: int | None = None,
    ) -> VerifyEmbeddingStatusResult:
        conn = self.require_conn()
        clauses = [
            "r.status='active'",
            "a.media_type='image'",
            "e.model_id=?",
            "e.qdrant_collection=?",
            "e.status IN ('active', 'missing_vector')",
            "e.content_signature=a.content_signature",
        ]
        params: list[Any] = [self.embedder.model_id, self.settings.qdrant_collection]
        if root_id:
            clauses.append("a.root_id=?")
            params.append(root_id)
        normalized_folder = folder_path.replace("\\", "/").strip("/") if folder_path else ""
        if normalized_folder:
            clauses.append("a.relative_path LIKE ?")
            params.append(f"{normalized_folder}/%")
        sql = f"""
            SELECT e.embedding_id
            FROM embeddings e
            JOIN assets a ON a.asset_id=e.asset_id
            JOIN library_roots r ON r.root_id=a.root_id
            WHERE {" AND ".join(clauses)}
            ORDER BY e.updated_at ASC
        """
        if limit is not None:
            sql += " LIMIT ?"
            params.append(max(1, limit))
        rows = conn.execute(sql, params).fetchall()
        embedding_ids = [row["embedding_id"] for row in rows]
        if not embedding_ids:
            return {"checked_embeddings": 0, "missing_vectors": 0, "updated_records": 0, "restored_records": 0}
        points_exist = getattr(self.vector_store, "points_exist", None)
        if points_exist is None:
            existing_ids = set(embedding_ids)
        else:
            existing_ids: set[str] = set()
            for index in range(0, len(embedding_ids), 256):
                batch = embedding_ids[index : index + 256]
                existing_ids.update(points_exist(self.settings.qdrant_collection, batch))
        missing_ids = [embedding_id for embedding_id in embedding_ids if embedding_id not in existing_ids]
        restored_ids = [embedding_id for embedding_id in embedding_ids if embedding_id in existing_ids]
        if missing_ids or restored_ids:
            with transaction(conn, mode="IMMEDIATE"):
                if missing_ids:
                    conn.executemany(
                        """
                        UPDATE embeddings
                        SET status='missing_vector', updated_at=CURRENT_TIMESTAMP
                        WHERE embedding_id=?
                        """,
                        [(embedding_id,) for embedding_id in missing_ids],
                    )
                if restored_ids:
                    conn.executemany(
                        """
                        UPDATE embeddings
                        SET status='active', updated_at=CURRENT_TIMESTAMP
                        WHERE embedding_id=? AND status='missing_vector'
                        """,
                        [(embedding_id,) for embedding_id in restored_ids],
                    )
        return {
            "checked_embeddings": len(embedding_ids),
            "missing_vectors": len(missing_ids),
            "updated_records": len(missing_ids) + len(restored_ids),
            "restored_records": len(restored_ids),
        }

    def compact_job_history(self, *, keep_recent_jobs: int = 30, prune_terminal_pending: bool = True) -> CompactJobHistoryResult:
        with self._lock:
            return compact_job_history_records(
                self.require_conn(),
                keep_recent_jobs=keep_recent_jobs,
                prune_terminal_pending=prune_terminal_pending,
            )

    def run_storage_maintenance(
        self,
        *,
        keep_recent_jobs: int = 30,
        checkpoint: bool = True,
        vacuum: bool = False,
        cleanup_temp_video_proxies: bool = True,
        cleanup_legacy_video_proxies: bool = True,
        cleanup_image_cluster_results: bool = True,
    ) -> StorageMaintenanceResult:
        with self._lock:
            return run_storage_maintenance_tasks(
                self.settings,
                self.require_conn(),
                cleanup_temp_video_proxies=self.cleanup_temp_video_proxies,
                keep_recent_jobs=keep_recent_jobs,
                checkpoint=checkpoint,
                vacuum=vacuum,
                cleanup_temp_video_proxies_enabled=cleanup_temp_video_proxies,
                cleanup_legacy_video_proxies_enabled=cleanup_legacy_video_proxies,
                cleanup_image_cluster_results_enabled=cleanup_image_cluster_results,
            )

    def cleanup_legacy_video_proxies(self) -> LegacyVideoProxyCleanupResult:
        with self._lock:
            return cleanup_legacy_video_proxies_for_settings(self.settings, self.require_conn())
