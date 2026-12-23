from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any, Callable

from backend.app.core.config import Settings
from backend.app.core.errors import NotFoundError
from backend.app.domains.scanner.scanner import (
    backfill_metadata as scanner_backfill_metadata,
    backfill_missing_embeddings_with_context,
    backfill_missing_thumbnails_parallel,
    scan_root_with_context,
)
from backend.app.infrastructure.vector_store import InMemoryVectorStore, QdrantVectorStore
from .infrastructure.sqlite.database import connect_database, init_schema
from .dtos.job import JobRunResult
from .domains.jobs.runtime import TERMINAL_JOB_STATUSES, JobRuntimeService
from .workflow_context import ScanWorkflowContext


class ImportService:
    def __init__(
        self,
        *,
        settings: Settings,
        lock: threading.RLock,
        require_conn: Callable[[], sqlite3.Connection],
        vector_store: InMemoryVectorStore | QdrantVectorStore,
        embedder: Any,
        release_embedder: Callable[[], None],
        delete_invalid_thumbnail_artifacts: Callable[..., int],
    ):
        self.settings = settings
        self._lock = lock
        self.require_conn = require_conn
        self.vector_store = vector_store
        self.embedder = embedder
        self.release_embedder = release_embedder
        self.delete_invalid_thumbnail_artifacts = delete_invalid_thumbnail_artifacts

    def scan_root(
        self,
        root_id: str,
        job_id: str | None = None,
        *,
        extract_metadata: bool = True,
        include_jpegs: bool = True,
        allowed_relative_paths: set[str] | list[str] | None = None,
    ) -> JobRunResult:
        with self._lock:
            conn = self.require_conn()
            root = conn.execute("SELECT * FROM library_roots WHERE root_id=? AND status='active'", (root_id,)).fetchone()
            if not root:
                raise NotFoundError("root not found")
            if not Path(root["root_path"]).exists():
                conn.execute(
                    """
                    UPDATE library_roots
                    SET status='offline',
                        offline_since=COALESCE(offline_since, CURRENT_TIMESTAMP)
                    WHERE root_id=?
                    """,
                    (root_id,),
                )
                conn.execute(
                    """
                    UPDATE assets
                    SET file_status='missing',
                        missing_since=COALESCE(missing_since, CURRENT_TIMESTAMP),
                        updated_at=CURRENT_TIMESTAMP
                    WHERE root_id=? AND file_status='online'
                    """,
                    (root_id,),
                )
                conn.commit()
                if job_id:
                    runtime = JobRuntimeService(conn)
                    if runtime.job_exists(job_id) and runtime.get_job(job_id)["status"] not in TERMINAL_JOB_STATUSES:
                        runtime.fail_job(job_id, "root offline", actor="import-worker")
                    conn.commit()
                return {"root_id": root_id, "status": "offline", "total_files": 0, "processed_files": 0}
            root_path = Path(root["root_path"])
            context = self._scan_context(root_id, root_path)

        scan_conn = connect_database(self.settings.db_path)
        init_schema(scan_conn)
        try:
            return scan_root_with_context(
                scan_conn,
                context,
                generate_thumbnails=False,
                generate_embeddings=False,
                job_id=job_id,
                extract_file_metadata=extract_metadata,
                include_jpegs=include_jpegs,
                allowed_relative_paths=allowed_relative_paths,
            )
        finally:
            scan_conn.close()
            self.release_embedder()

    def backfill_metadata(
        self,
        root_id: str,
        limit: int | None = None,
        *,
        folder_path: str | None = None,
        allowed_asset_ids: list[str] | set[str] | None = None,
        job_id: str | None = None,
    ) -> JobRunResult:
        with self._lock:
            conn = self.require_conn()
            root = conn.execute("SELECT * FROM library_roots WHERE root_id=? AND status='active'", (root_id,)).fetchone()
            if not root:
                raise NotFoundError("root not found")
            root_path = Path(root["root_path"])
        metadata_conn = connect_database(self.settings.db_path)
        init_schema(metadata_conn)
        try:
            return scanner_backfill_metadata(
                metadata_conn,
                root_id=root_id,
                root_path=root_path,
                exiftool_path=self.settings.exiftool_path,
                limit=limit,
                folder_path=folder_path,
                allowed_asset_ids=allowed_asset_ids,
                job_id=job_id,
                metadata_workers=self.settings.metadata_workers,
            )
        finally:
            metadata_conn.close()

    def backfill_thumbnails(
        self,
        root_id: str,
        limit: int | None = None,
        *,
        force: bool = False,
        folder_path: str | None = None,
        priority_asset_ids: list[str] | None = None,
        allowed_asset_ids: list[str] | set[str] | None = None,
        job_id: str | None = None,
    ) -> JobRunResult:
        del force
        with self._lock:
            conn = self.require_conn()
            root = conn.execute("SELECT * FROM library_roots WHERE root_id=? AND status='active'", (root_id,)).fetchone()
            if not root:
                raise NotFoundError("root not found")
            self.delete_invalid_thumbnail_artifacts(root_id, folder_path=folder_path)
            root_path = Path(root["root_path"])
        thumbnail_conn = connect_database(self.settings.db_path)
        init_schema(thumbnail_conn)
        try:
            return backfill_missing_thumbnails_parallel(
                thumbnail_conn,
                root_id=root_id,
                root_path=root_path,
                sidecar_path=self.settings.derived_dir,
                limit=limit,
                folder_path=folder_path,
                priority_asset_ids=priority_asset_ids,
                allowed_asset_ids=allowed_asset_ids,
                thumbnail_workers=self.settings.thumbnail_workers,
                thumbnail_item_timeout_seconds=self.settings.thumbnail_item_timeout_seconds,
                raw_full_decode_fallback=self.settings.raw_full_decode_fallback,
                job_id=job_id,
            )
        finally:
            thumbnail_conn.close()

    def backfill_embeddings(
        self,
        root_id: str,
        limit: int | None = None,
        *,
        folder_path: str | None = None,
        priority_asset_ids: list[str] | None = None,
        allowed_asset_ids: list[str] | set[str] | None = None,
        job_id: str | None = None,
    ) -> JobRunResult:
        with self._lock:
            conn = self.require_conn()
            root = conn.execute("SELECT * FROM library_roots WHERE root_id=? AND status='active'", (root_id,)).fetchone()
            if not root:
                raise NotFoundError("root not found")
            root_path = Path(root["root_path"])
            context = self._scan_context(root_id, root_path)
        embedding_conn = connect_database(self.settings.db_path)
        try:
            init_schema(embedding_conn)
            return backfill_missing_embeddings_with_context(
                embedding_conn,
                context,
                limit=limit,
                folder_path=folder_path,
                priority_asset_ids=priority_asset_ids,
                allowed_asset_ids=allowed_asset_ids,
                job_id=job_id,
            )
        finally:
            embedding_conn.close()
            self.release_embedder()

    def _scan_context(self, root_id: str, root_path: Path) -> ScanWorkflowContext:
        return ScanWorkflowContext(
            root_id=root_id,
            root_path=root_path,
            sidecar_path=self.settings.derived_dir,
            vector_store=self.vector_store,
            embedder=self.embedder,
            qdrant_collection=self.settings.qdrant_collection,
            vector_dim=self.settings.embedding_dim,
            exiftool_path=self.settings.exiftool_path,
            embedding_batch_size=self.settings.openclip_batch_size,
            thumbnail_workers=self.settings.thumbnail_workers,
            raw_full_decode_fallback=self.settings.raw_full_decode_fallback,
        )
