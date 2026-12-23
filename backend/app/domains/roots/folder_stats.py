from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from backend.app.dtos.asset import FacetBucket, MetadataFacets
from backend.app.dtos.root import FolderNode, FolderStatsDto

IGNORED_SYSTEM_FILENAMES = {".ds_store", "thumbs.db", "desktop.ini"}
IGNORED_SYSTEM_DIRNAMES = {"__macosx"}
FOLDER_FACET_GROUPS = {
    "file_format": "formats",
    "camera_make": "camera_makes",
    "camera_model": "camera_models",
    "lens_model": "lens_models",
    "shot_year": "shot_years",
    "shot_month": "shot_months",
    "shot_day": "shot_days",
}
FOLDER_FACET_RESPONSE_KEYS = {
    "file_format": "file_formats",
    "camera_make": "camera_makes",
    "camera_model": "camera_models",
    "lens_model": "lens_models",
    "shot_year": "shot_years",
    "shot_month": "shot_months",
    "shot_day": "shot_days",
}


def is_ignored_relative_path(relative_path: str) -> bool:
    parts = relative_path.replace("\\", "/").split("/")
    for part in parts:
        if not part:
            continue
        name = Path(part).name
        lowered = name.lower()
        if name.startswith("._") or lowered in IGNORED_SYSTEM_FILENAMES or lowered in IGNORED_SYSTEM_DIRNAMES:
            return True
    return False


def normalize_folder_path(folder_path: str | None) -> str:
    normalized = (folder_path or "").replace("\\", "/").strip("/")
    while "//" in normalized:
        normalized = normalized.replace("//", "/")
    return normalized


def normalize_media_types(media_types: list[str] | None) -> list[str]:
    selected = [item for item in (media_types or []) if item in {"image", "video"}]
    return selected or ["image", "video"]


def empty_folder_stats() -> FolderStatsDto:
    return {
        "asset_count": 0,
        "image_count": 0,
        "video_count": 0,
        "formats": {"all": {}, "image": {}, "video": {}},
        "camera_makes": {"all": {}, "image": {}, "video": {}},
        "camera_models": {"all": {}, "image": {}, "video": {}},
        "lens_models": {"all": {}, "image": {}, "video": {}},
        "shot_years": {"all": {}, "image": {}, "video": {}},
        "shot_months": {"all": {}, "image": {}, "video": {}},
        "shot_days": {"all": {}, "image": {}, "video": {}},
    }


def folder_counts_from_assets(asset_rows) -> dict[str, FolderStatsDto]:
    counts: dict[str, FolderStatsDto] = {"": empty_folder_stats()}

    def row_value(row, key: str):
        if isinstance(row, sqlite3.Row):
            return row[key] if key in row.keys() else None
        return row.get(key)

    def bump_counter(group: dict[str, dict[str, int]], media_type: str, value: str | None) -> None:
        normalized_value = (value or "").strip()
        if not normalized_value:
            return
        group["all"][normalized_value] = int(group["all"].get(normalized_value, 0)) + 1
        if media_type in {"image", "video"}:
            group[media_type][normalized_value] = int(group[media_type].get(normalized_value, 0)) + 1

    def bump(folder_path: str, media_type: str, row) -> None:
        bucket = counts.setdefault(folder_path, empty_folder_stats())
        bucket["asset_count"] += 1
        if media_type == "image":
            bucket["image_count"] += 1
        elif media_type == "video":
            bucket["video_count"] += 1
        bump_counter(bucket["formats"], media_type, row_value(row, "file_format"))
        bump_counter(bucket["camera_makes"], media_type, row_value(row, "camera_make"))
        bump_counter(bucket["camera_models"], media_type, row_value(row, "camera_model"))
        bump_counter(bucket["lens_models"], media_type, row_value(row, "lens_model"))
        shot_at = row_value(row, "shot_at")
        shot_year = row_value(row, "shot_year")
        shot_month = row_value(row, "shot_month")
        shot_day = row_value(row, "shot_day")
        if shot_at:
            shot_text = str(shot_at)
            shot_year = shot_year or (shot_text[:4] if len(shot_text) >= 4 else None)
            shot_month = shot_month or (shot_text[5:7] if len(shot_text) >= 7 else None)
            shot_day = shot_day or (shot_text[8:10] if len(shot_text) >= 10 else None)
        bump_counter(bucket["shot_years"], media_type, shot_year)
        bump_counter(bucket["shot_months"], media_type, shot_month)
        bump_counter(bucket["shot_days"], media_type, shot_day)

    for row in asset_rows:
        relative_path = row_value(row, "relative_path")
        media_type = row_value(row, "media_type")
        normalized = relative_path.replace("\\", "/").strip("/") if relative_path else ""
        if not normalized or is_ignored_relative_path(normalized):
            continue
        bump("", media_type, row)
        parts = normalized.split("/")[:-1]
        current_parts: list[str] = []
        for part in parts:
            if not part:
                continue
            current_parts.append(part)
            bump("/".join(current_parts), media_type, row)
    return counts


def folder_name(folder_path: str) -> str:
    return folder_path.rsplit("/", 1)[-1] if folder_path else ""


def folder_parent(folder_path: str) -> str | None:
    if not folder_path:
        return None
    if "/" not in folder_path:
        return ""
    return folder_path.rsplit("/", 1)[0]


def directory_tree_from_folder_rows(rows, total_count: int) -> FolderNode:
    root: FolderNode = {"name": "", "path": "", "asset_count": total_count, "children": []}
    lookup: dict[str, FolderNode] = {"": root}
    for row in rows:
        folder_path = row["folder_path"]
        if not folder_path:
            root["asset_count"] = row["asset_count"]
            continue
        lookup[folder_path] = {
            "name": row["name"] or folder_name(folder_path),
            "path": folder_path,
            "asset_count": row["asset_count"],
            "children": [],
        }
    for row in rows:
        folder_path = row["folder_path"]
        if not folder_path:
            continue
        parent_path = row["parent_path"] if row["parent_path"] is not None else ""
        lookup.get(parent_path, root)["children"].append(lookup[folder_path])
    for node in lookup.values():
        node["children"].sort(key=lambda item: item["name"].lower())
    return root


def directory_tree_from_assets(relative_paths: list[str]) -> FolderNode:
    root: FolderNode = {"name": "", "path": "", "asset_count": 0, "children": []}
    lookup: dict[str, FolderNode] = {"": root}
    for relative_path in relative_paths:
        normalized = relative_path.replace("\\", "/").strip("/")
        if not normalized:
            continue
        root["asset_count"] += 1
        parts = normalized.split("/")[:-1]
        current_path = ""
        for part in parts:
            current_path = f"{current_path}/{part}".strip("/")
            node = lookup.get(current_path)
            if node is None:
                node = {"name": part, "path": current_path, "asset_count": 0, "children": []}
                lookup[current_path] = node
                parent_path = "/".join(current_path.split("/")[:-1])
                lookup[parent_path]["children"].append(node)
            node["asset_count"] += 1
    for node in lookup.values():
        node["children"].sort(key=lambda item: item["name"].lower())
    return root


def cached_folder_facets(
    conn,
    root_id: str | None,
    folder_path: str,
    media_types: list[str] | None,
) -> MetadataFacets | None:
    if not root_id:
        return None
    selected = normalize_media_types(media_types)
    media_key = "image" if selected == ["image"] else "video" if selected == ["video"] else "all"
    cached_rows = _cached_folder_facet_rows(conn, root_id, normalize_folder_path(folder_path), media_key)
    if cached_rows:
        return _metadata_facets_from_folder_facet_rows(cached_rows)

    row = conn.execute(
        """
        SELECT format_counts_json, camera_make_counts_json, camera_model_counts_json,
               lens_model_counts_json, shot_year_counts_json, shot_month_counts_json,
               shot_day_counts_json
        FROM asset_folders
        WHERE root_id=? AND folder_path=?
        """,
        (root_id, normalize_folder_path(folder_path)),
    ).fetchone()
    if not row or not row["format_counts_json"]:
        return None

    def parse_counts(column: str, *, sort_by_value: bool = False) -> list[FacetBucket]:
        try:
            data = json.loads(row[column] or "{}")
        except Exception:
            data = {}
        counts = data.get(media_key) if isinstance(data, dict) else {}
        if not isinstance(counts, dict):
            counts = {}
        items = [{"value": str(value), "count": int(count or 0)} for value, count in counts.items() if value and int(count or 0) > 0]
        if sort_by_value:
            items.sort(key=lambda item: item["value"])
        else:
            items.sort(key=lambda item: (-item["count"], item["value"]))
        return items[:200]

    return {
        "camera_makes": parse_counts("camera_make_counts_json"),
        "camera_models": parse_counts("camera_model_counts_json"),
        "lens_models": parse_counts("lens_model_counts_json"),
        "file_formats": parse_counts("format_counts_json"),
        "scan_statuses": [],
        "shot_years": parse_counts("shot_year_counts_json", sort_by_value=True),
        "shot_months": parse_counts("shot_month_counts_json", sort_by_value=True),
        "shot_days": parse_counts("shot_day_counts_json", sort_by_value=True),
    }


def replace_folder_facets(conn, root_id: str, folder_counts: dict[str, FolderStatsDto]) -> None:
    conn.execute("DELETE FROM folder_facets WHERE root_id=?", (root_id,))
    rows: list[tuple[str, str, str, str, str, int]] = []
    for folder_path, counts in folder_counts.items():
        for facet_type, group_key in FOLDER_FACET_GROUPS.items():
            group = counts.get(group_key, {})
            if not isinstance(group, dict):
                continue
            for media_type in ("all", "image", "video"):
                values = group.get(media_type, {})
                if not isinstance(values, dict):
                    continue
                for value, count in values.items():
                    normalized_value = str(value).strip()
                    normalized_count = int(count or 0)
                    if normalized_value and normalized_count > 0:
                        rows.append((root_id, folder_path, media_type, facet_type, normalized_value, normalized_count))
    conn.executemany(
        """
        INSERT INTO folder_facets(root_id, folder_path, media_type, facet_type, facet_value, count, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(root_id, folder_path, media_type, facet_type, facet_value) DO UPDATE SET
          count=excluded.count,
          updated_at=CURRENT_TIMESTAMP
        """,
        rows,
    )


def _cached_folder_facet_rows(conn, root_id: str, folder_path: str, media_key: str):
    try:
        return conn.execute(
            """
            SELECT facet_type, facet_value, count
            FROM folder_facets
            WHERE root_id=? AND folder_path=? AND media_type=?
            """,
            (root_id, folder_path, media_key),
        ).fetchall()
    except sqlite3.OperationalError:
        return []


def _metadata_facets_from_folder_facet_rows(rows) -> MetadataFacets:
    buckets: dict[str, list[FacetBucket]] = {key: [] for key in FOLDER_FACET_RESPONSE_KEYS.values()}
    for row in rows:
        response_key = FOLDER_FACET_RESPONSE_KEYS.get(row["facet_type"])
        if not response_key:
            continue
        count = int(row["count"] or 0)
        value = str(row["facet_value"] or "")
        if value and count > 0:
            buckets[response_key].append({"value": value, "count": count})
    for response_key, items in buckets.items():
        if response_key in {"shot_years", "shot_months", "shot_days"}:
            items.sort(key=lambda item: item["value"])
        else:
            items.sort(key=lambda item: (-item["count"], item["value"]))
        buckets[response_key] = items[:200]
    return {
        "camera_makes": buckets["camera_makes"],
        "camera_models": buckets["camera_models"],
        "lens_models": buckets["lens_models"],
        "file_formats": buckets["file_formats"],
        "scan_statuses": [],
        "shot_years": buckets["shot_years"],
        "shot_months": buckets["shot_months"],
        "shot_days": buckets["shot_days"],
    }
