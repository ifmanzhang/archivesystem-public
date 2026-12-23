from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.app.core.config import Settings
from backend.app.domains.jobs.runtime.status import TERMINAL_JOB_STATUSES
from backend.app.dtos.storage import StorageCleanupFailure, StorageCleanupPayload
from backend.app.infrastructure.sqlite.transactions import transaction


def delete_unreferenced_qdrant_collections(
    *,
    settings: Settings,
    vector_store: Any,
    conn,
    failures: list[StorageCleanupFailure],
    extra_collections: set[str] | None = None,
) -> None:
    referenced = {
        row["qdrant_collection"] for row in conn.execute("SELECT DISTINCT qdrant_collection FROM embeddings WHERE qdrant_collection IS NOT NULL").fetchall()
    }
    candidates = {settings.qdrant_collection, "image_embeddings_v1"}
    if extra_collections:
        candidates.update(extra_collections)
    for collection in sorted(candidate for candidate in candidates if candidate and candidate not in referenced):
        delete_collection = getattr(vector_store, "delete_collection", None)
        if not callable(delete_collection):
            continue
        try:
            delete_collection(collection)
        except Exception as exc:
            failures.append({"kind": "collection", "id": collection, "error": str(exc)})


def execute_cleanup_payload(
    *,
    settings: Settings,
    vector_store: Any,
    conn,
    payload: StorageCleanupPayload,
    plan_root_id: str | None,
    plan_folder_path: str | None,
) -> tuple[int, int, list[StorageCleanupFailure]]:
    failures: list[StorageCleanupFailure] = []
    deleted_bytes = 0
    deleted_artifacts = 0
    deleted_artifact_ids: list[str] = []

    for artifact in payload.get("artifacts", []):
        artifact_path = artifact.get("stored_artifact_path") or artifact.get("artifact_path")
        target = settings.derived_dir / Path(artifact_path)
        try:
            if target.exists():
                size_bytes = target.stat().st_size
                target.unlink()
                deleted_bytes += size_bytes
            deleted_artifact_ids.append(artifact["artifact_id"])
            deleted_artifacts += 1
        except OSError as exc:
            failures.append({"kind": "artifact", "id": artifact["artifact_id"], "error": str(exc)})

    embeddings = payload.get("embeddings", [])
    by_collection: dict[str, list[str]] = {}
    for item in embeddings:
        by_collection.setdefault(item["qdrant_collection"], []).append(item["embedding_id"])
    # Filesystem I/O above runs without a SQLite transaction. Publish the
    # successful artifact deletes and delete_pending vector intent atomically
    # before making non-transactional Qdrant calls below.
    with transaction(conn):
        if deleted_artifact_ids:
            conn.executemany(
                "DELETE FROM derived_artifacts WHERE artifact_id=?",
                [(artifact_id,) for artifact_id in deleted_artifact_ids],
            )
        for embedding in embeddings:
            conn.execute(
                "UPDATE embeddings SET status='delete_pending', updated_at=CURRENT_TIMESTAMP WHERE embedding_id=?",
                (embedding["embedding_id"],),
            )

    for collection, embedding_ids in by_collection.items():
        try:
            delete_many = getattr(vector_store, "delete_embeddings", None)
            if callable(delete_many):
                delete_many(collection, embedding_ids)
            else:
                for embedding_id in embedding_ids:
                    vector_store.delete_embedding(collection, embedding_id)
            # Qdrant is non-transactional. Only after its delete succeeds do we
            # atomically publish the matching SQLite deletions.
            with transaction(conn):
                conn.executemany("DELETE FROM embeddings WHERE embedding_id=?", [(embedding_id,) for embedding_id in embedding_ids])
                remaining = conn.execute(
                    "SELECT COUNT(*) AS count FROM embeddings WHERE qdrant_collection=?",
                    (collection,),
                ).fetchone()["count"]
            if remaining == 0:
                delete_collection = getattr(vector_store, "delete_collection", None)
                if callable(delete_collection):
                    try:
                        delete_collection(collection)
                    except Exception as exc:
                        failures.append({"kind": "collection", "id": collection, "error": str(exc)})
        except Exception as exc:
            for embedding_id in embedding_ids:
                failures.append({"kind": "embedding", "id": embedding_id, "error": str(exc)})

    if "embeddings" in payload.get("types", []) and not plan_root_id and not plan_folder_path:
        delete_unreferenced_qdrant_collections(
            settings=settings,
            vector_store=vector_store,
            conn=conn,
            failures=failures,
            extra_collections=set(by_collection),
        )

    scan_jobs = payload.get("scan_jobs", [])
    if scan_jobs:
        terminal_statuses = tuple(sorted(TERMINAL_JOB_STATUSES))
        status_placeholders = ",".join("?" for _ in terminal_statuses)
        with transaction(conn):
            conn.executemany(
                f"DELETE FROM jobs WHERE job_id=? AND status IN ({status_placeholders})",
                [(job["job_id"], *terminal_statuses) for job in scan_jobs],
            )

    return deleted_bytes, deleted_artifacts, failures
