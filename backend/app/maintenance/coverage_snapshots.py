from __future__ import annotations

import hashlib
from typing import Any

from backend.app.domains.roots.folder_stats import normalize_folder_path


def coverage_snapshot_key(
    *,
    root_id: str | None,
    folder_path: str | None,
    media_types: list[str] | None,
    model_id: str,
    qdrant_collection: str,
) -> tuple[str, str, str, str]:
    normalized_folder = normalize_folder_path(folder_path) or ""
    media_key = ",".join(sorted(item for item in (media_types or ["image"]) if item in {"image", "video"}))
    root_key = root_id or ""
    raw_key = "|".join([root_key, normalized_folder, media_key, model_id, qdrant_collection])
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest(), root_key, normalized_folder, media_key


def update_coverage_snapshot(
    conn,
    *,
    root_id: str | None,
    folder_path: str | None,
    media_types: list[str] | None,
    model_id: str,
    qdrant_collection: str,
    total_count: int,
    thumbnail_fast: int | None = None,
    thumbnail_verified: int | None = None,
    embedding_fast: int | None = None,
    embedding_verified: int | None = None,
    verified_at: str | None = None,
    stale_reason: str | None = None,
) -> None:
    snapshot_id, root_key, normalized_folder, media_key = coverage_snapshot_key(
        root_id=root_id,
        folder_path=folder_path,
        media_types=media_types,
        model_id=model_id,
        qdrant_collection=qdrant_collection,
    )
    existing = conn.execute(
        "SELECT * FROM coverage_snapshots WHERE snapshot_id=?",
        (snapshot_id,),
    ).fetchone()
    current_thumbnail_fast = int(existing["thumbnail_fast"] if existing else 0)
    current_embedding_fast = int(existing["embedding_fast"] if existing else 0)
    conn.execute(
        """
        INSERT INTO coverage_snapshots(
          snapshot_id, root_id, folder_path, media_types, model_id, qdrant_collection,
          total_count, thumbnail_fast, thumbnail_verified, embedding_fast, embedding_verified,
          verified_at, stale_reason, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(snapshot_id) DO UPDATE SET
          total_count=excluded.total_count,
          thumbnail_fast=excluded.thumbnail_fast,
          thumbnail_verified=COALESCE(excluded.thumbnail_verified, coverage_snapshots.thumbnail_verified),
          embedding_fast=excluded.embedding_fast,
          embedding_verified=COALESCE(excluded.embedding_verified, coverage_snapshots.embedding_verified),
          verified_at=COALESCE(excluded.verified_at, coverage_snapshots.verified_at),
          stale_reason=excluded.stale_reason,
          updated_at=CURRENT_TIMESTAMP
        """,
        (
            snapshot_id,
            root_key,
            normalized_folder,
            media_key,
            model_id,
            qdrant_collection,
            int(total_count),
            int(thumbnail_fast if thumbnail_fast is not None else current_thumbnail_fast),
            thumbnail_verified,
            int(embedding_fast if embedding_fast is not None else current_embedding_fast),
            embedding_verified,
            verified_at,
            stale_reason,
        ),
    )


def mark_coverage_snapshots_stale(
    conn,
    *,
    root_id: str | None = None,
    folder_path: str | None = None,
    reason: str,
) -> None:
    clauses = []
    params: list[Any] = []
    if root_id is not None:
        clauses.append("root_id=?")
        params.append(root_id)
    normalized_folder = normalize_folder_path(folder_path)
    if normalized_folder:
        clauses.append("(folder_path='' OR folder_path=? OR folder_path LIKE ?)")
        params.extend([normalized_folder, f"{normalized_folder}/%"])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    conn.execute(
        f"""
        UPDATE coverage_snapshots
        SET stale_reason=?,
            thumbnail_verified=NULL,
            embedding_verified=NULL,
            verified_at=NULL,
            updated_at=CURRENT_TIMESTAMP
        {where}
        """,
        [reason, *params],
    )
