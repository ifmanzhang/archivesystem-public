from __future__ import annotations

from typing import Any

from backend.app.infrastructure.sqlite.database import rows_to_dicts
from backend.app.core.errors import NotFoundError
from backend.app.core.path_utils import normalize_folder_path
from backend.app.domains.video.video_dtos import VideoAssetRow


def resolve_video_targets(
    conn,
    *,
    root_id: str | None,
    folder_path: str | None,
    asset_id: str | None,
    asset_ids: list[str] | set[str] | None = None,
    limit: int | None,
) -> tuple[str, Any, list[VideoAssetRow]]:
    target_root_id = root_id
    selected_asset_ids = _selected_asset_ids(asset_id=asset_id, asset_ids=asset_ids)
    if selected_asset_ids:
        placeholders = ",".join("?" for _ in selected_asset_ids)
        row = conn.execute(
            f"""
            SELECT root_id, COUNT(*) AS asset_count
            FROM assets
            WHERE asset_id IN ({placeholders}) AND media_type='video'
            GROUP BY root_id
            """,
            selected_asset_ids,
        ).fetchall()
        if not row:
            raise NotFoundError("video asset not found")
        if len(row) != 1 or int(row[0]["asset_count"] or 0) != len(selected_asset_ids):
            raise ValueError("selected video assets must belong to one active root")
        if target_root_id and target_root_id != row[0]["root_id"]:
            raise ValueError("selected video assets do not belong to root")
        target_root_id = row[0]["root_id"]
    if not target_root_id:
        raise ValueError("root_id or asset_id is required")
    root = conn.execute(
        "SELECT * FROM library_roots WHERE root_id=? AND status='active'",
        (target_root_id,),
    ).fetchone()
    if not root:
        raise NotFoundError("active root not found")
    clauses = ["a.root_id=?", "a.media_type='video'", "a.file_status='online'"]
    params: list[Any] = [target_root_id]
    if selected_asset_ids:
        clauses.append(f"a.asset_id IN ({','.join('?' for _ in selected_asset_ids)})")
        params.extend(selected_asset_ids)
    normalized_folder = normalize_folder_path(folder_path)
    if normalized_folder:
        clauses.append("(a.relative_path=? OR a.relative_path LIKE ? ESCAPE '\\')")
        params.extend([normalized_folder, f"{_escape_like(normalized_folder)}/%"])
    sql = f"""
        SELECT a.*
        FROM assets a
        WHERE {' AND '.join(clauses)}
        ORDER BY a.updated_at ASC, a.relative_path ASC
    """
    if limit is not None:
        sql += " LIMIT ?"
        params.append(max(1, int(limit)))
    assets: list[VideoAssetRow] = rows_to_dicts(conn.execute(sql, params).fetchall())
    return target_root_id, root, assets


def _selected_asset_ids(*, asset_id: str | None, asset_ids: list[str] | set[str] | None) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in [asset_id, *(asset_ids or [])]:
        safe = str(value or "").strip()
        if safe and safe not in seen:
            seen.add(safe)
            result.append(safe)
    return result


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
