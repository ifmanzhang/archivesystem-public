from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.app.core.ids import embedding_id_for, segment_id_for
from backend.app.media_types import RAW_EXTENSIONS
from backend.app.domains.scanner.scanner_models import EmbeddingTask
from backend.app.domains.scanner.scanner_progress import utc_now
from backend.app.infrastructure.image_embedding_router import ImageEmbeddingTarget
from backend.app.infrastructure.vector_store import InMemoryVectorStore, QdrantVectorStore


def ensure_primary_image_embedding_task(
    conn,
    *,
    asset_id: str,
    file_path: Path,
    content_signature: str,
    vector_store: InMemoryVectorStore | QdrantVectorStore | None = None,
    embedder,
    qdrant_collection: str,
    vector_dim: int,
) -> EmbeddingTask | None:
    del vector_store
    target = ImageEmbeddingTarget(
        embedder=embedder,
        model_id=embedder.model_id,
        qdrant_collection=qdrant_collection,
        vector_dim=vector_dim,
    )
    return _ensure_primary_image_embedding_task_for_target(
        conn,
        asset_id=asset_id,
        file_path=file_path,
        content_signature=content_signature,
        target=target,
    )


def ensure_primary_image_embedding_tasks(
    conn,
    *,
    asset_id: str,
    file_path: Path,
    content_signature: str,
    vector_store: InMemoryVectorStore | QdrantVectorStore | None = None,
    embedder,
    qdrant_collection: str,
    vector_dim: int,
) -> list[EmbeddingTask]:
    del vector_store
    tasks: list[EmbeddingTask] = []
    for target in image_embedding_targets(embedder, qdrant_collection=qdrant_collection, vector_dim=vector_dim):
        task = _ensure_primary_image_embedding_task_for_target(
            conn,
            asset_id=asset_id,
            file_path=file_path,
            content_signature=content_signature,
            target=target,
        )
        if task is not None:
            tasks.append(task)
    return tasks


def image_embedding_targets(embedder, *, qdrant_collection: str, vector_dim: int) -> list[ImageEmbeddingTarget]:
    target_factory = getattr(embedder, "image_embedding_targets", None)
    if callable(target_factory):
        targets = target_factory(default_collection=qdrant_collection, default_dim=vector_dim)
        return list(targets)
    return [
        ImageEmbeddingTarget(
            embedder=embedder,
            model_id=embedder.model_id,
            qdrant_collection=qdrant_collection,
            vector_dim=vector_dim,
        )
    ]


def _ensure_primary_image_embedding_task_for_target(
    conn,
    *,
    asset_id: str,
    file_path: Path,
    content_signature: str,
    target: ImageEmbeddingTarget,
) -> EmbeddingTask | None:
    locator = {"role": "primary"}
    locator_json = json.dumps(locator, sort_keys=True, separators=(",", ":"))
    segment_id = segment_id_for(asset_id, "image_primary", locator)
    conn.execute(
        """
        INSERT INTO segments(segment_id, asset_id, segment_type, locator_json, ordinal, status)
        VALUES (?, ?, 'image_primary', ?, 0, 'active')
        ON CONFLICT(asset_id, segment_type, locator_json) DO UPDATE SET status='active'
        """,
        (segment_id, asset_id, locator_json),
    )

    embedding_id = embedding_id_for(
        segment_id,
        target.model_id,
        target.qdrant_collection,
        content_signature,
    )
    existing = conn.execute(
        """
        SELECT embedding_id, content_signature
        FROM embeddings
        WHERE segment_id=? AND model_id=? AND qdrant_collection=?
        """,
        (segment_id, target.model_id, target.qdrant_collection),
    ).fetchone()
    if existing and existing["embedding_id"] != embedding_id:
        old_embedding_id = existing["embedding_id"]
    elif existing and existing["content_signature"] == content_signature:
        return None
    else:
        old_embedding_id = None

    return EmbeddingTask(
        asset_id=asset_id,
        segment_id=segment_id,
        embedding_id=embedding_id,
        old_embedding_id=old_embedding_id,
        file_path=file_path,
        content_signature=content_signature,
        vector_dim=target.vector_dim,
        model_id=target.model_id,
        qdrant_collection=target.qdrant_collection,
    )


def write_embedding_batch(
    conn,
    tasks: list[EmbeddingTask],
    *,
    vector_store: InMemoryVectorStore | QdrantVectorStore,
    embedder,
    qdrant_collection: str,
    sidecar_path: Path,
) -> None:
    created_at = utc_now(conn)
    for (model_id, collection), group in _group_tasks_by_target(tasks, default_model_id=embedder.model_id, default_collection=qdrant_collection).items():
        target_embedder = _embedder_for_target(embedder, model_id=model_id, qdrant_collection=collection)
        vectors = target_embedder.embed_files_batch(
            [(embedding_input_path(conn, task, sidecar_path), task.content_signature) for task in group]
        )
        if len(vectors) != len(group):
            raise RuntimeError("Embedding batch returned an unexpected number of vectors")
        points: list[tuple[str, list[float], dict[str, Any]]] = []
        for task, (_path, vector) in zip(group, vectors):
            payload = {
                "media_type": "image",
                "segment_type": "image_primary",
                "asset_id": task.asset_id,
                "segment_id": task.segment_id,
                "model_id": model_id,
                "created_at": created_at,
            }
            points.append((task.embedding_id, vector, payload))
        vector_store.upsert_embeddings(collection, points)
        for task in group:
            conn.execute(
                """
                INSERT INTO embeddings(
                  embedding_id, asset_id, segment_id, model_id, qdrant_collection,
                  status, vector_dim, content_signature
                )
                VALUES (?, ?, ?, ?, ?, 'active', ?, ?)
                ON CONFLICT(segment_id, model_id, qdrant_collection) DO UPDATE SET
                  embedding_id=excluded.embedding_id,
                  asset_id=excluded.asset_id,
                  status='active',
                  vector_dim=excluded.vector_dim,
                  content_signature=excluded.content_signature,
                  updated_at=CURRENT_TIMESTAMP
                """,
                (
                    task.embedding_id,
                    task.asset_id,
                    task.segment_id,
                    model_id,
                    collection,
                    task.vector_dim,
                    task.content_signature,
                ),
            )
            conn.execute(
                """
                UPDATE assets
                SET scan_status=CASE
                      WHEN scan_status='metadata_only' THEN 'metadata_only'
                      ELSE 'indexed'
                    END,
                    scan_error=CASE
                      WHEN scan_status='metadata_only' THEN scan_error
                      ELSE NULL
                    END,
                    updated_at=CURRENT_TIMESTAMP
                WHERE asset_id=?
                """,
                (task.asset_id,),
            )
            if task.old_embedding_id:
                vector_store.delete_embedding(collection, task.old_embedding_id)
    conn.commit()


def embedding_input_path(conn, task: EmbeddingTask, sidecar_path: Path) -> Path:
    if task.file_path.suffix.lower() not in RAW_EXTENSIONS:
        return task.file_path
    row = conn.execute(
        """
        SELECT COALESCE(artifact_path, relative_path) AS artifact_path
        FROM derived_artifacts
        WHERE asset_id=? AND artifact_type IN ('thumbnail', 'thumbnail_jpeg')
        """,
        (task.asset_id,),
    ).fetchone()
    if row:
        candidate = (sidecar_path / row["artifact_path"]).resolve()
        if candidate.exists() and candidate.is_file():
            return candidate
    return task.file_path


def _group_tasks_by_target(
    tasks: list[EmbeddingTask],
    *,
    default_model_id: str,
    default_collection: str,
) -> dict[tuple[str, str], list[EmbeddingTask]]:
    grouped: dict[tuple[str, str], list[EmbeddingTask]] = {}
    for task in tasks:
        key = (task.model_id or default_model_id, task.qdrant_collection or default_collection)
        grouped.setdefault(key, []).append(task)
    return grouped


def _embedder_for_target(embedder, *, model_id: str, qdrant_collection: str):
    resolver = getattr(embedder, "image_embedding_embedder", None)
    if callable(resolver):
        return resolver(model_id, qdrant_collection)
    return embedder
