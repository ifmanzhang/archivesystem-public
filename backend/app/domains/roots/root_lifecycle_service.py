from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any, Callable

from backend.app.core.config import Settings
from backend.app.infrastructure.sqlite.database import rows_to_dicts
from backend.app.dtos.root import RootAvailabilityDto, RootRecordDto, RootRemoveResultDto
from backend.app.dtos.storage import StorageCleanupArtifact, StorageCleanupEmbedding
from backend.app.core.errors import NotFoundError
from backend.app.domains.roots.root_repository import RootRepository
from backend.app.core.security import ensure_app_derived, resolve_directory
from backend.app.core.system_utils import delete_sidecar_file
from backend.app.infrastructure.vector_store import InMemoryVectorStore, QdrantVectorStore


def add_root(
    *,
    settings: Settings,
    lock: threading.RLock,
    require_conn: Callable[[], sqlite3.Connection],
    path: str,
) -> RootRecordDto:
    with lock:
        conn = require_conn()
        repo = RootRepository(conn)
        root_path = resolve_directory(path)
        sidecar_path = ensure_app_derived(settings.app_data)
        existing = repo.find_by_path_case_insensitive(str(root_path))
        if existing:
            root = repo.reactivate(
                root_id=existing["root_id"],
                root_path=str(root_path),
                sidecar_path=str(sidecar_path),
                display_name=root_path.name or str(root_path),
            )
            conn.commit()
            return root
        root = repo.create(
            display_name=root_path.name or str(root_path),
            root_path=str(root_path),
            sidecar_path=str(sidecar_path),
        )
        conn.commit()
        return root


def list_roots(*, require_conn: Callable[[], sqlite3.Connection]) -> list[RootRecordDto]:
    conn = require_conn()
    return RootRepository(conn).active_or_offline_roots()


def refresh_root_availability(
    *,
    lock: threading.RLock,
    require_conn: Callable[[], sqlite3.Connection],
) -> RootAvailabilityDto:
    with lock:
        conn = require_conn()
        repo = RootRepository(conn)
        rows = repo.active_or_offline_root_paths()
        offline = 0
        active = 0
        for root in rows:
            exists = Path(root["root_path"]).exists()
            if exists:
                active += 1
                repo.mark_active(root["root_id"])
            else:
                offline += 1
                repo.mark_offline(root["root_id"])
        conn.commit()
        return {"active_roots": active, "offline_roots": offline}


def remove_root(
    *,
    settings: Settings,
    lock: threading.RLock,
    require_conn: Callable[[], sqlite3.Connection],
    vector_store: InMemoryVectorStore | QdrantVectorStore,
    root_id: str,
    purge_generated: bool = False,
) -> RootRemoveResultDto:
    with lock:
        conn = require_conn()
        root = conn.execute("SELECT * FROM library_roots WHERE root_id=?", (root_id,)).fetchone()
        if not root:
            raise NotFoundError("root not found")

        if not purge_generated:
            conn.execute("UPDATE library_roots SET status='removed' WHERE root_id=?", (root_id,))
            conn.commit()
            return {"root_id": root_id, "removed": True, "purged": False}

        artifact_paths = _artifact_paths_for_root(conn, root_id)
        embeddings = _embeddings_for_root(conn, root_id)
        _delete_embeddings_for_root(conn, vector_store, root_id, embeddings)
        for item in artifact_paths:
            delete_sidecar_file(
                settings.derived_dir if item.get("artifact_path") else Path(item["sidecar_path"]),
                item["relative_path"],
            )

        conn.execute("DELETE FROM library_roots WHERE root_id=?", (root_id,))
        conn.commit()
        return {
            "root_id": root_id,
            "removed": True,
            "purged": True,
            "deleted_embeddings": len(embeddings),
            "deleted_artifacts": len(artifact_paths),
        }


def _artifact_paths_for_root(conn: sqlite3.Connection, root_id: str) -> list[StorageCleanupArtifact]:
    return rows_to_dicts(
        conn.execute(
            """
            SELECT COALESCE(d.artifact_path, d.relative_path) AS relative_path,
                   d.artifact_path,
                   r.sidecar_path
            FROM derived_artifacts d
            JOIN assets a ON a.asset_id = d.asset_id
            JOIN library_roots r ON r.root_id = a.root_id
            WHERE a.root_id=?
            """,
            (root_id,),
        ).fetchall()
    )


def _embeddings_for_root(conn: sqlite3.Connection, root_id: str) -> list[StorageCleanupEmbedding]:
    return rows_to_dicts(
        conn.execute(
            """
            SELECT embedding_id, qdrant_collection
            FROM embeddings
            WHERE asset_id IN (SELECT asset_id FROM assets WHERE root_id=?)
            """,
            (root_id,),
        ).fetchall()
    )


def _delete_embeddings_for_root(
    conn: sqlite3.Connection,
    vector_store: InMemoryVectorStore | QdrantVectorStore,
    root_id: str,
    embeddings: list[StorageCleanupEmbedding],
) -> None:
    by_collection: dict[str, list[str]] = {}
    for item in embeddings:
        by_collection.setdefault(item["qdrant_collection"], []).append(item["embedding_id"])
    for collection, embedding_ids in by_collection.items():
        delete_many = getattr(vector_store, "delete_embeddings", None)
        if callable(delete_many):
            delete_many(collection, embedding_ids)
        else:
            for embedding_id in embedding_ids:
                vector_store.delete_embedding(collection, embedding_id)
        remaining = conn.execute(
            """
            SELECT COUNT(*) AS count
            FROM embeddings e
            JOIN assets a ON a.asset_id=e.asset_id
            WHERE e.qdrant_collection=? AND a.root_id<>?
            """,
            (collection, root_id),
        ).fetchone()["count"]
        if remaining == 0:
            delete_collection = getattr(vector_store, "delete_collection", None)
            if callable(delete_collection):
                delete_collection(collection)

