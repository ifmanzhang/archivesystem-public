from __future__ import annotations

import base64
import json
from typing import Any

from backend.app.core.path_utils import normalize_folder_path, normalize_media_types


def can_use_folder_count_cache(**filters: Any) -> bool:
    if not filters.get("root_id"):
        return False
    ignored_keys = {"root_id"}
    return not any(value for key, value in filters.items() if key not in ignored_keys)


def cached_folder_asset_count(conn, root_id: str | None, folder_path: str | None, media_types: list[str] | None) -> int | None:
    if not root_id:
        return None
    normalized_folder = normalize_folder_path(folder_path)
    row = conn.execute(
        """
        SELECT asset_count, image_count, video_count
        FROM asset_folders
        WHERE root_id=? AND folder_path=?
        """,
        (root_id, normalized_folder),
    ).fetchone()
    if not row:
        return None
    selected = normalize_media_types(media_types)
    if selected == ["image"]:
        return int(row["image_count"] or 0)
    if selected == ["video"]:
        return int(row["video_count"] or 0)
    return int(row["asset_count"] or 0)


def asset_cursor_token(row, sort_by: str) -> str | None:
    if row is None:
        return None
    sort_value = asset_cursor_sort_value(row, sort_by)
    payload = {
        "sort": sort_value,
        "null": 1 if sort_value in (None, "") else 0,
        "path": str(row["relative_path"] or "").lower(),
        "asset_id": row["asset_id"],
    }
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(encoded).decode("ascii").rstrip("=")


def asset_cursor_clause(cursor: str, sort_by: str, sort_column: str, direction: str) -> tuple[str, list[Any]]:
    try:
        padded = cursor + ("=" * (-len(cursor) % 4))
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except Exception:
        return "", []
    if not isinstance(payload, dict):
        return "", []
    null_value = int(payload.get("null") or 0)
    path_value = str(payload.get("path") or "")
    asset_id = str(payload.get("asset_id") or "")
    sort_value = payload.get("sort")
    sort_expr = f"COALESCE({sort_column}, '')"
    if sort_by in {"filename", "relative_path", "file_format", "media_type"}:
        sort_expr = f"COALESCE({sort_column}, '')"
        sort_value = str(sort_value or "")
    elif sort_by in {"file_size", "size_bytes"}:
        sort_expr = "a.size_bytes"
        sort_value = int(sort_value or 0)
    else:
        sort_value = str(sort_value or "")
    null_expr = f"CASE WHEN {sort_column} IS NULL OR {sort_column}='' THEN 1 ELSE 0 END"
    comparator = ">" if direction == "ASC" else "<"
    return (
        f"""
        AND (
          {null_expr} > ?
          OR (
            {null_expr} = ?
            AND (
              {sort_expr} {comparator} ?
              OR (
                {sort_expr} = ?
                AND (
                  lower(a.relative_path) > ?
                  OR (lower(a.relative_path)=? AND a.asset_id>?)
                )
              )
            )
          )
        )
        """,
        [null_value, null_value, sort_value, sort_value, path_value, path_value, asset_id],
    )


def asset_cursor_sort_value(row, sort_by: str) -> Any:
    if sort_by in {"filename", "relative_path"}:
        return str(row["relative_path"] or "").lower()
    if sort_by == "shot_at":
        return row["shot_at"] or ""
    if sort_by == "file_format":
        return str(row["file_format"] or "").lower()
    if sort_by == "media_type":
        return str(row["media_type"] or "").lower()
    if sort_by in {"file_size", "size_bytes"}:
        return int(row["size_bytes"] or 0)
    return row["updated_at"] or ""


def non_system_asset_clauses(alias: str | None = None) -> list[str]:
    column = f"{alias}.relative_path" if alias else "relative_path"
    normalized = f"replace(lower({column}), '\\', '/')"
    return [
        f"{column} IS NOT NULL",
        f"{normalized} NOT IN ('.ds_store', 'thumbs.db', 'desktop.ini')",
        f"{normalized} NOT LIKE '._%'",
        f"{normalized} NOT LIKE '%/._%'",
        f"{normalized} NOT LIKE '__macosx/%'",
        f"{normalized} NOT LIKE '%/__macosx/%'",
    ]


def format_segment_label(index: Any, start_ms: Any, end_ms: Any) -> str:
    def timecode(value: Any) -> str:
        try:
            total = max(0, int(value or 0) // 1000)
        except Exception:
            total = 0
        minutes, seconds = divmod(total, 60)
        hours, minutes = divmod(minutes, 60)
        if hours:
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"

    try:
        number = int(index or 0) + 1
    except Exception:
        number = 1
    return f"子镜头 {number:02d} · {timecode(start_ms)}-{timecode(end_ms)}"

