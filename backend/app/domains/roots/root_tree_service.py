from __future__ import annotations

import json
import sqlite3
from typing import Any, Callable

from backend.app.domains.roots.folder_stats import (
    directory_tree_from_folder_rows,
    folder_counts_from_assets,
    folder_name,
    folder_parent,
    replace_folder_facets,
)
from backend.app.dtos.root import FolderNode, RootTreeCacheValue, RootTreeItem, RootTreeMediaCacheValue
from backend.app.core.path_utils import normalize_media_types
from backend.app.domains.roots.root_repository import RootRepository
from backend.app.core.system_utils import is_database_locked

RootTreeCache = dict[str, RootTreeCacheValue]
RootTreeMediaCache = dict[tuple[str, tuple[str, ...]], RootTreeMediaCacheValue]


def list_root_tree(
    *,
    require_conn: Callable[[], sqlite3.Connection],
    root_tree_cache: RootTreeCache,
    root_tree_media_cache: RootTreeMediaCache,
    ensure_asset_folder_index_func: Callable[[sqlite3.Connection, str, tuple[int, str | None]], None],
    media_types: list[str] | None = None,
) -> list[RootTreeItem]:
    conn = require_conn()
    repo = RootRepository(conn)
    roots = repo.active_or_offline_roots()
    selected_media_types = normalize_media_types(media_types)
    output: list[RootTreeItem] = []
    for root in roots:
        all_signature = repo.asset_signature(root["root_id"])
        signature = repo.asset_signature(root["root_id"], selected_media_types) if selected_media_types else all_signature
        node = _cached_tree_node(
            conn=conn,
            repo=repo,
            root_id=root["root_id"],
            signature=signature,
            all_signature=all_signature,
            selected_media_types=selected_media_types,
            root_tree_cache=root_tree_cache,
            root_tree_media_cache=root_tree_media_cache,
            ensure_asset_folder_index_func=ensure_asset_folder_index_func,
        )
        item = dict(root)
        item["tree"] = node
        item["asset_count"] = node["asset_count"]
        item["file_status_counts"] = repo.file_status_counts(root["root_id"], selected_media_types)
        output.append(item)
    return output


def _cached_tree_node(
    *,
    conn: sqlite3.Connection,
    repo: RootRepository,
    root_id: str,
    signature: tuple[int, str | None],
    all_signature: tuple[int, str | None],
    selected_media_types: list[str] | None,
    root_tree_cache: RootTreeCache,
    root_tree_media_cache: RootTreeMediaCache,
    ensure_asset_folder_index_func: Callable[[sqlite3.Connection, str, tuple[int, str | None]], None],
) -> FolderNode:
    index_ready = True
    try:
        ensure_asset_folder_index_func(conn, root_id, all_signature)
    except sqlite3.OperationalError as exc:
        if not is_database_locked(exc):
            raise
        index_ready = False
        try:
            conn.rollback()
        except sqlite3.Error:
            pass

    if selected_media_types:
        media_key = (root_id, tuple(selected_media_types))
        cached = root_tree_media_cache.get(media_key)
        if cached and cached[0] == signature:
            return cached[1]
        node = directory_tree_from_folder_rows(repo.folder_rows(root_id, selected_media_types), signature[0])
        if index_ready:
            root_tree_media_cache[media_key] = (signature, node)
        return node

    cached = root_tree_cache.get(root_id)
    if cached and cached[0] == signature:
        return cached[1]
    node = directory_tree_from_folder_rows(repo.folder_rows(root_id), signature[0])
    if index_ready:
        root_tree_cache[root_id] = (signature, node)
    return node


def ensure_asset_folder_index(
    conn: sqlite3.Connection,
    root_id: str,
    signature: tuple[int, str | None],
    *,
    root_tree_cache: RootTreeCache,
    root_tree_media_cache: RootTreeMediaCache,
) -> None:
    repo = RootRepository(conn)
    state = repo.folder_index_state(root_id)
    if state and int(state["asset_count"] or 0) == signature[0] and state["max_asset_updated_at"] == signature[1]:
        root_folder = repo.root_folder_index_row(root_id)
        if (
            root_folder
            and int(root_folder["image_count"] or 0) + int(root_folder["video_count"] or 0) >= int(root_folder["asset_count"] or 0)
            and root_folder["format_counts_json"]
        ):
            return
    rows = repo.asset_rows_for_folder_index(root_id)
    folder_counts = folder_counts_from_assets(rows)
    conn.execute("DELETE FROM asset_folders WHERE root_id=?", (root_id,))
    conn.executemany(
        """
        INSERT OR REPLACE INTO asset_folders(
          root_id, folder_path, name, parent_path, asset_count, image_count, video_count,
          format_counts_json, camera_make_counts_json, camera_model_counts_json, lens_model_counts_json,
          shot_year_counts_json, shot_month_counts_json, shot_day_counts_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                root_id,
                folder_path,
                folder_name(folder_path),
                folder_parent(folder_path),
                counts["asset_count"],
                counts["image_count"],
                counts["video_count"],
                json.dumps(counts["formats"], ensure_ascii=False, sort_keys=True),
                json.dumps(counts["camera_makes"], ensure_ascii=False, sort_keys=True),
                json.dumps(counts["camera_models"], ensure_ascii=False, sort_keys=True),
                json.dumps(counts["lens_models"], ensure_ascii=False, sort_keys=True),
                json.dumps(counts["shot_years"], ensure_ascii=False, sort_keys=True),
                json.dumps(counts["shot_months"], ensure_ascii=False, sort_keys=True),
                json.dumps(counts["shot_days"], ensure_ascii=False, sort_keys=True),
            )
            for folder_path, counts in folder_counts.items()
        ],
    )
    replace_folder_facets(conn, root_id, folder_counts)
    conn.execute(
        """
        INSERT INTO asset_folder_state(root_id, asset_count, max_asset_updated_at, rebuilt_at)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(root_id) DO UPDATE SET
          asset_count=excluded.asset_count,
          max_asset_updated_at=excluded.max_asset_updated_at,
          rebuilt_at=CURRENT_TIMESTAMP
        """,
        (root_id, signature[0], signature[1]),
    )
    conn.commit()
    root_tree_cache.pop(root_id, None)
    for key in list(root_tree_media_cache):
        if key[0] == root_id:
            root_tree_media_cache.pop(key, None)

