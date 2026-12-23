from __future__ import annotations

from typing import Any

from backend.app.domains.assets.metadata_status import normal_exif_sql
from backend.app.domains.thumbnails.derivatives import CURRENT_THUMBNAIL_GENERATION_METHODS
from backend.app.media_types import is_ignored_relative_path


def missing_thumbnail_rows(
    conn,
    *,
    root_id: str,
    folder_path: str | None = None,
    asset_ids: list[str] | set[str] | tuple[str, ...] | None = None,
    limit: int | None = None,
) -> list[Any]:
    current_methods = sorted(CURRENT_THUMBNAIL_GENERATION_METHODS)
    method_placeholders = ",".join("?" for _ in current_methods)
    missing_condition = f"(d.artifact_id IS NULL OR COALESCE(d.generation_method, '') NOT IN ({method_placeholders}))"
    sql = """
        SELECT a.asset_id, a.relative_path
        FROM assets a
        LEFT JOIN derived_artifacts d
          ON d.asset_id = a.asset_id AND d.artifact_type IN ('thumbnail', 'thumbnail_jpeg')
        WHERE a.root_id=?
          AND a.media_type='image'
          AND __MISSING_THUMBNAIL_CONDITION__
        ORDER BY a.updated_at ASC, a.relative_path ASC
    """.replace("__MISSING_THUMBNAIL_CONDITION__", missing_condition)
    params: list[Any] = [root_id, *current_methods]
    normalized_folder = folder_path.replace("\\", "/").strip("/") if folder_path else ""
    if normalized_folder:
        sql = sql.replace(
            f"AND {missing_condition}",
            f"AND {missing_condition}\n          AND a.relative_path LIKE ?",
        )
        params.append(f"{normalized_folder}/%")
    selected_asset_ids = _normalized_asset_ids(asset_ids)
    if asset_ids is not None:
        if not selected_asset_ids:
            return []
        placeholders = ",".join("?" for _ in selected_asset_ids)
        sql = sql.replace(
            "ORDER BY a.updated_at ASC",
            f"AND a.asset_id IN ({placeholders})\n        ORDER BY a.updated_at ASC",
        )
        params.extend(selected_asset_ids)
    if limit is not None:
        sql += " LIMIT ?"
        params.append(max(1, limit))
    return [row for row in conn.execute(sql, params).fetchall() if not is_ignored_relative_path(row["relative_path"])]


def metadata_backfill_rows(
    conn,
    *,
    root_id: str,
    folder_path: str | None = None,
    asset_ids: list[str] | set[str] | tuple[str, ...] | None = None,
    limit: int | None = None,
) -> list[Any]:
    sql = f"""
        SELECT a.asset_id, a.relative_path, a.file_format
        FROM assets a
        WHERE a.root_id=?
          AND a.file_status='online'
          AND a.media_type='image'
          AND NOT {normal_exif_sql("a")}
        ORDER BY a.updated_at ASC, a.relative_path ASC
    """
    params: list[Any] = [root_id]
    normalized_folder = folder_path.replace("\\", "/").strip("/") if folder_path else ""
    if normalized_folder:
        sql = sql.replace(
            "ORDER BY a.updated_at ASC",
            "AND a.relative_path LIKE ?\n        ORDER BY a.updated_at ASC",
        )
        params.append(f"{normalized_folder}/%")
    selected_asset_ids = _normalized_asset_ids(asset_ids)
    if asset_ids is not None:
        if not selected_asset_ids:
            return []
        placeholders = ",".join("?" for _ in selected_asset_ids)
        sql = sql.replace(
            "ORDER BY a.updated_at ASC",
            f"AND a.asset_id IN ({placeholders})\n        ORDER BY a.updated_at ASC",
        )
        params.extend(selected_asset_ids)
    if limit is not None:
        sql += " LIMIT ?"
        params.append(max(1, limit))
    return [row for row in conn.execute(sql, params).fetchall() if not is_ignored_relative_path(row["relative_path"])]


def missing_embedding_rows(
    conn,
    *,
    root_id: str,
    model_id: str,
    qdrant_collection: str,
    folder_path: str | None = None,
    asset_ids: list[str] | set[str] | tuple[str, ...] | None = None,
    limit: int | None = None,
) -> list[Any]:
    sql = """
        SELECT a.asset_id, a.relative_path, a.content_signature
        FROM assets a
        LEFT JOIN segments s
          ON s.asset_id = a.asset_id
         AND s.segment_type = 'image_primary'
         AND s.locator_json = '{"role":"primary"}'
        LEFT JOIN embeddings e
          ON e.segment_id = s.segment_id
         AND e.model_id = ?
         AND e.qdrant_collection = ?
         AND e.content_signature = a.content_signature
         AND e.status = 'active'
        WHERE a.root_id = ?
          AND a.media_type = 'image'
          AND e.embedding_id IS NULL
        ORDER BY a.updated_at ASC, a.relative_path ASC
    """
    params: list[Any] = [model_id, qdrant_collection, root_id]
    normalized_folder = folder_path.replace("\\", "/").strip("/") if folder_path else ""
    if normalized_folder:
        sql = sql.replace(
            "AND e.embedding_id IS NULL",
            "AND e.embedding_id IS NULL\n          AND a.relative_path LIKE ?",
        )
        params.append(f"{normalized_folder}/%")
    selected_asset_ids = _normalized_asset_ids(asset_ids)
    if asset_ids is not None:
        if not selected_asset_ids:
            return []
        placeholders = ",".join("?" for _ in selected_asset_ids)
        sql = sql.replace(
            "ORDER BY a.updated_at ASC",
            f"AND a.asset_id IN ({placeholders})\n        ORDER BY a.updated_at ASC",
        )
        params.extend(selected_asset_ids)
    if limit is not None:
        sql += " LIMIT ?"
        params.append(max(1, limit))
    return list(conn.execute(sql, params).fetchall())


def _normalized_asset_ids(asset_ids: list[str] | set[str] | tuple[str, ...] | None) -> list[str]:
    if asset_ids is None:
        return []
    seen: set[str] = set()
    result: list[str] = []
    for asset_id in asset_ids:
        safe = str(asset_id or "").strip()
        if safe and safe not in seen:
            seen.add(safe)
            result.append(safe)
    return result
