from __future__ import annotations

import json
from typing import Any, Mapping

from backend.app.dtos.saved_views import SavedViewKind, SavedViewSortDir


SAVED_VIEW_KINDS = {"saved_search", "smart_view"}
SAVED_VIEW_SORT_DIRS = {"asc", "desc"}
ASSET_SORT_COLUMNS = {
    "updated_at": "a.updated_at",
    "filename": "lower(a.relative_path)",
    "relative_path": "lower(a.relative_path)",
    "shot_at": "a.shot_at",
    "file_format": "lower(a.file_format)",
    "media_type": "lower(a.media_type)",
    "file_size": "a.size_bytes",
    "size_bytes": "a.size_bytes",
}
LISTING_QUERY_KEYS = {
    "query",
    "media_type",
    "media_types",
    "tag",
    "camera_make",
    "camera_model",
    "lens_model",
    "shot_from",
    "shot_to",
    "file_format",
    "camera_model_include",
    "camera_model_exclude",
    "lens_model_include",
    "lens_model_exclude",
    "file_format_include",
    "file_format_exclude",
    "shot_year_include",
    "shot_year_exclude",
    "shot_month_include",
    "shot_month_exclude",
    "shot_day_include",
    "shot_day_exclude",
    "is_raw",
    "scan_status",
    "root_id",
    "folder_path",
    "page_size",
    "quick_view_id",
}


def sanitize_listing_query(query_json: Mapping[str, Any]) -> dict[str, Any]:
    sanitized: dict[str, Any] = {}
    for key, value in dict(query_json).items():
        if key not in LISTING_QUERY_KEYS:
            continue
        if value in (None, "", []):
            continue
        if key.endswith("_include") or key.endswith("_exclude") or key == "media_types":
            items = [str(item).strip() for item in value] if isinstance(value, list) else [str(value).strip()]
            items = [item for item in items if item]
            if items:
                sanitized[key] = items
            continue
        if key == "is_raw":
            sanitized[key] = bool(value)
            continue
        if key == "page_size":
            try:
                sanitized[key] = min(max(1, int(value)), 200)
            except Exception:
                continue
            continue
        sanitized[key] = str(value).strip() if not isinstance(value, bool) else value
    return sanitized


def _clean_saved_view_fields(
    *,
    name: str,
    kind: str,
    query_json: Mapping[str, Any] | None,
    sort_by: str,
    sort_dir: str,
) -> dict[str, Any]:
    return {
        "name": _normalize_name(name),
        "kind": _normalize_kind(kind),
        "query_json": _normalize_query_json(query_json or {}),
        "sort_by": _normalize_sort_by(sort_by),
        "sort_dir": _normalize_sort_dir(sort_dir),
    }


def _normalize_name(value: Any) -> str:
    name = str(value or "").strip()
    if not name:
        raise ValueError("saved view name is required")
    if len(name) > 120:
        raise ValueError("saved view name must be 120 characters or fewer")
    return name


def _normalize_kind(value: Any) -> SavedViewKind:
    kind = str(value or "saved_search").strip()
    if kind not in SAVED_VIEW_KINDS:
        raise ValueError(f"unsupported saved view kind: {kind}")
    return kind  # type: ignore[return-value]


def _normalize_sort_by(value: Any) -> str:
    sort_by = str(value or "updated_at").strip()
    if sort_by not in ASSET_SORT_COLUMNS:
        raise ValueError(f"unsupported saved view sort_by: {sort_by}")
    return sort_by


def _normalize_sort_dir(value: Any) -> SavedViewSortDir:
    sort_dir = str(value or "desc").strip().lower()
    if sort_dir not in SAVED_VIEW_SORT_DIRS:
        raise ValueError(f"unsupported saved view sort_dir: {sort_dir}")
    return sort_dir  # type: ignore[return-value]


def _normalize_query_json(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError("query_json must be an object")
    normalized = dict(value)
    json.dumps(normalized)
    return normalized


def _dump_query_json(value: Mapping[str, Any]) -> str:
    return json.dumps(dict(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _string_or_none(value: Any) -> str | None:
    if value in (None, ""):
        return None
    return str(value)


def _asset_order_by(sort_by: str, sort_dir: str) -> str:
    sort_column = ASSET_SORT_COLUMNS.get(sort_by, "a.updated_at")
    direction = "ASC" if sort_dir.lower() == "asc" else "DESC"
    null_guard = f"CASE WHEN {sort_column} IS NULL OR {sort_column}='' THEN 1 ELSE 0 END ASC"
    return f"{null_guard}, {sort_column} {direction}, lower(a.relative_path) ASC, a.asset_id ASC"


__all__ = [
    "ASSET_SORT_COLUMNS",
    "LISTING_QUERY_KEYS",
    "SAVED_VIEW_KINDS",
    "SAVED_VIEW_SORT_DIRS",
    "_asset_order_by",
    "_clean_saved_view_fields",
    "_dump_query_json",
    "_normalize_kind",
    "_normalize_name",
    "_normalize_query_json",
    "_normalize_sort_by",
    "_normalize_sort_dir",
    "_string_or_none",
    "sanitize_listing_query",
]
