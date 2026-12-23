from __future__ import annotations

from datetime import datetime
import json
from typing import Any, Mapping

from backend.app.core.errors import NotFoundError
from backend.app.core.ids import new_id
from backend.app.domains.assets.asset_listing_query import AssetFilterQuery
from backend.app.domains.assets.saved_view_query import (
    ASSET_SORT_COLUMNS,
    LISTING_QUERY_KEYS,
    SAVED_VIEW_KINDS,
    SAVED_VIEW_SORT_DIRS,
    _asset_order_by,
    _clean_saved_view_fields,
    _dump_query_json,
    _normalize_kind,
    _normalize_name,
    _normalize_query_json,
    _normalize_sort_by,
    _normalize_sort_dir,
    _string_or_none,
    sanitize_listing_query,
)
from backend.app.domains.assets.saved_view_quick_views import (
    BUILTIN_QUICK_VIEWS,
    build_quick_view_filter_scope,
    list_builtin_quick_views,
    quick_view_definition,
)
from backend.app.dtos.saved_views import (
    ListingViewResolutionDto,
    SavedViewDto,
    SavedViewKind,
    SavedViewSortDir,
)


SAVED_VIEWS_SCHEMA = """
CREATE TABLE IF NOT EXISTS saved_views (
  saved_view_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('saved_search', 'smart_view')),
  query_json TEXT NOT NULL DEFAULT '{}',
  sort_by TEXT NOT NULL DEFAULT 'updated_at',
  sort_dir TEXT NOT NULL DEFAULT 'desc',
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_saved_views_kind_updated
ON saved_views(kind, updated_at DESC);
"""

_UNSET = object()


def ensure_saved_views_schema(conn) -> None:
    conn.executescript(SAVED_VIEWS_SCHEMA)


def list_saved_views(conn, *, kind: str | None = None) -> list[SavedViewDto]:
    ensure_saved_views_schema(conn)
    params: list[Any] = []
    where = ""
    if kind:
        normalized_kind = _normalize_kind(kind)
        where = "WHERE kind=?"
        params.append(normalized_kind)
    rows = conn.execute(
        f"""
        SELECT *
        FROM saved_views
        {where}
        ORDER BY updated_at DESC, name ASC
        """,
        params,
    ).fetchall()
    return [_row_to_saved_view(row) for row in rows]


def get_saved_view(conn, saved_view_id: str) -> SavedViewDto:
    ensure_saved_views_schema(conn)
    row = conn.execute(
        "SELECT * FROM saved_views WHERE saved_view_id=?",
        (saved_view_id,),
    ).fetchone()
    if not row:
        raise NotFoundError("saved view not found")
    return _row_to_saved_view(row)


def create_saved_view(
    conn,
    *,
    name: str,
    kind: str = "saved_search",
    query_json: Mapping[str, Any] | None = None,
    sort_by: str = "updated_at",
    sort_dir: str = "desc",
) -> SavedViewDto:
    ensure_saved_views_schema(conn)
    saved_view_id = new_id()
    clean = _clean_saved_view_fields(
        name=name,
        kind=kind,
        query_json=query_json,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    conn.execute(
        """
        INSERT INTO saved_views(saved_view_id, name, kind, query_json, sort_by, sort_dir)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            saved_view_id,
            clean["name"],
            clean["kind"],
            _dump_query_json(clean["query_json"]),
            clean["sort_by"],
            clean["sort_dir"],
        ),
    )
    return get_saved_view(conn, saved_view_id)


def update_saved_view(
    conn,
    saved_view_id: str,
    *,
    name: Any = _UNSET,
    kind: Any = _UNSET,
    query_json: Any = _UNSET,
    sort_by: Any = _UNSET,
    sort_dir: Any = _UNSET,
) -> SavedViewDto:
    ensure_saved_views_schema(conn)
    get_saved_view(conn, saved_view_id)
    updates: list[str] = []
    params: list[Any] = []
    if name is not _UNSET:
        updates.append("name=?")
        params.append(_normalize_name(name))
    if kind is not _UNSET:
        updates.append("kind=?")
        params.append(_normalize_kind(kind))
    if query_json is not _UNSET:
        updates.append("query_json=?")
        params.append(_dump_query_json(_normalize_query_json(query_json)))
    if sort_by is not _UNSET:
        updates.append("sort_by=?")
        params.append(_normalize_sort_by(sort_by))
    if sort_dir is not _UNSET:
        updates.append("sort_dir=?")
        params.append(_normalize_sort_dir(sort_dir))
    if not updates:
        return get_saved_view(conn, saved_view_id)
    updates.append("updated_at=CURRENT_TIMESTAMP")
    conn.execute(
        f"UPDATE saved_views SET {', '.join(updates)} WHERE saved_view_id=?",
        (*params, saved_view_id),
    )
    return get_saved_view(conn, saved_view_id)


def delete_saved_view(conn, saved_view_id: str) -> None:
    ensure_saved_views_schema(conn)
    cur = conn.execute("DELETE FROM saved_views WHERE saved_view_id=?", (saved_view_id,))
    if cur.rowcount == 0:
        raise NotFoundError("saved view not found")


def saved_view_asset_listing_params(conn, saved_view_id: str) -> dict[str, Any]:
    view = get_saved_view(conn, saved_view_id)
    params = sanitize_listing_query(view["query_json"])
    params["sort_by"] = view["sort_by"]
    params["sort_dir"] = view["sort_dir"]
    return params


def resolve_listing_view(
    conn,
    *,
    saved_view_id: str | None = None,
    quick_view_id: str | None = None,
    model_id: str,
    qdrant_collection: str,
    now: datetime | str | None = None,
    base_filters: AssetFilterQuery | None = None,
) -> ListingViewResolutionDto:
    params = sanitize_listing_query(base_filters.to_mapping() if base_filters else {})
    result: ListingViewResolutionDto = {"params": dict(params)}
    selected_quick_view_id = quick_view_id
    if saved_view_id:
        saved_params = saved_view_asset_listing_params(conn, saved_view_id)
        selected_quick_view_id = quick_view_id or _string_or_none(saved_params.pop("quick_view_id", None))
        params = {**params, **saved_params}
        result["saved_view"] = get_saved_view(conn, saved_view_id)
        result["params"] = dict(params)
    if selected_quick_view_id:
        result["quick_view"] = quick_view_definition(selected_quick_view_id)
        result["scope"] = build_quick_view_filter_scope(
            selected_quick_view_id,
            filters=AssetFilterQuery.from_mapping(params),
            model_id=model_id,
            qdrant_collection=qdrant_collection,
            now=now,
        )
    return result


def count_quick_view_assets(
    conn,
    quick_view_id: str,
    *,
    filters: AssetFilterQuery | None = None,
    model_id: str,
    qdrant_collection: str,
    now: datetime | str | None = None,
) -> int:
    scope = build_quick_view_filter_scope(
        quick_view_id,
        filters=filters,
        model_id=model_id,
        qdrant_collection=qdrant_collection,
        now=now,
    )
    row = conn.execute(
        f"""
        SELECT COUNT(DISTINCT a.asset_id) AS count
        FROM assets a
        JOIN library_roots r ON r.root_id = a.root_id
        {scope["joins"]}
        WHERE {" AND ".join(scope["clauses"])}
        """,
        scope["params"],
    ).fetchone()
    return int(row["count"] if row else 0)


def list_quick_view_asset_ids(
    conn,
    quick_view_id: str,
    *,
    filters: AssetFilterQuery | None = None,
    model_id: str,
    qdrant_collection: str,
    now: datetime | str | None = None,
    limit: int | None = None,
) -> list[str]:
    scope = build_quick_view_filter_scope(
        quick_view_id,
        filters=filters,
        model_id=model_id,
        qdrant_collection=qdrant_collection,
        now=now,
    )
    order_by = _asset_order_by(scope["sort_by"], scope["sort_dir"])
    limit_clause = ""
    params = list(scope["params"])
    if limit is not None:
        limit_clause = "LIMIT ?"
        params.append(max(1, int(limit)))
    rows = conn.execute(
        f"""
        SELECT DISTINCT a.asset_id, a.relative_path, a.updated_at, a.shot_at,
               a.file_format, a.media_type, a.size_bytes
        FROM assets a
        JOIN library_roots r ON r.root_id = a.root_id
        {scope["joins"]}
        WHERE {" AND ".join(scope["clauses"])}
        ORDER BY {order_by}
        {limit_clause}
        """,
        params,
    ).fetchall()
    return [str(row["asset_id"]) for row in rows]


def _row_to_saved_view(row) -> SavedViewDto:
    item = dict(row)
    try:
        query_json = json.loads(item.get("query_json") or "{}")
    except Exception:
        query_json = {}
    if not isinstance(query_json, dict):
        query_json = {}
    return {
        "saved_view_id": str(item["saved_view_id"]),
        "name": str(item["name"]),
        "kind": _normalize_kind(item["kind"]),
        "query_json": query_json,
        "sort_by": _normalize_sort_by(item.get("sort_by") or "updated_at"),
        "sort_dir": _normalize_sort_dir(item.get("sort_dir") or "desc"),
        "created_at": str(item["created_at"]),
        "updated_at": str(item["updated_at"]),
    }


__all__ = [
    "BUILTIN_QUICK_VIEWS",
    "SAVED_VIEWS_SCHEMA",
    "build_quick_view_filter_scope",
    "count_quick_view_assets",
    "create_saved_view",
    "delete_saved_view",
    "ensure_saved_views_schema",
    "get_saved_view",
    "list_builtin_quick_views",
    "list_quick_view_asset_ids",
    "list_saved_views",
    "quick_view_definition",
    "resolve_listing_view",
    "sanitize_listing_query",
    "saved_view_asset_listing_params",
    "update_saved_view",
]
