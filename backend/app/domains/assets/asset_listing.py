from __future__ import annotations

import json
from typing import Any, Callable

from backend.app.domains.assets.asset_filters import facet, shot_date_facet
from backend.app.domains.assets.asset_listing_query import AssetFilterQuery, AssetListQuery, build_asset_filter_scope
from backend.app.domains.assets.saved_views import resolve_listing_view
from backend.app.domains.assets.asset_query_utils import (
    asset_cursor_clause,
    asset_cursor_token,
    cached_folder_asset_count,
    can_use_folder_count_cache,
    format_segment_label,
    non_system_asset_clauses,
)
from backend.app.domains.roots.folder_stats import cached_folder_facets
from backend.app.core.path_utils import folder_range_condition, normalize_folder_path, normalize_media_types
from backend.app.dtos.asset import AssetListResult, AssetPublic, MetadataFacets


PublicAssetFormatter = Callable[[Any], AssetPublic]


def list_assets(
    conn,
    listing_query: AssetListQuery,
    *,
    model_id: str,
    qdrant_collection: str,
    public_asset: PublicAssetFormatter,
) -> AssetListResult:
    filters = listing_query.filters
    sort_by = listing_query.sort_by
    sort_dir = listing_query.sort_dir
    page = listing_query.page
    page_size = listing_query.page_size
    cursor = listing_query.cursor
    saved_view_id = listing_query.saved_view_id
    quick_view_id = listing_query.quick_view_id
    has_listing_view = bool(saved_view_id or quick_view_id)
    if has_listing_view:
        resolution = resolve_listing_view(
            conn,
            saved_view_id=saved_view_id,
            quick_view_id=quick_view_id,
            model_id=model_id,
            qdrant_collection=qdrant_collection,
            base_filters=filters,
        )
        resolved_params = resolution["params"]
        sort_by = str(resolved_params.get("sort_by") or resolution.get("scope", {}).get("sort_by") or sort_by)
        sort_dir = str(resolved_params.get("sort_dir") or resolution.get("scope", {}).get("sort_dir") or sort_dir)
        page_size = int(resolved_params.get("page_size") or page_size)
        if "scope" in resolution:
            scope = resolution["scope"]
        else:
            scope = build_asset_filter_scope(AssetFilterQuery.from_mapping(resolved_params))
    else:
        scope = build_asset_filter_scope(filters)
    clauses = scope["clauses"]
    params = scope["params"]
    joins = scope["joins"]
    normalized_media_types = scope["normalized_media_types"]

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sort_columns = {
        "updated_at": "a.updated_at",
        "filename": "lower(a.relative_path)",
        "relative_path": "lower(a.relative_path)",
        "shot_at": "a.shot_at",
        "file_format": "lower(a.file_format)",
        "media_type": "lower(a.media_type)",
        "file_size": "a.size_bytes",
        "size_bytes": "a.size_bytes",
    }
    sort_column = sort_columns.get(sort_by, "a.updated_at")
    direction = "ASC" if sort_dir.lower() == "asc" else "DESC"
    null_guard = f"CASE WHEN {sort_column} IS NULL OR {sort_column}='' THEN 1 ELSE 0 END ASC"
    order_by = f"{null_guard}, {sort_column} {direction}, lower(a.relative_path) ASC, a.asset_id ASC"
    page = max(1, page)
    page_size = min(max(1, page_size), 200)
    offset = (page - 1) * page_size
    selected_media_type_set = set(normalized_media_types)
    expands_video_segments = bool(filters.media_type == "video" or selected_media_type_set == {"video"})

    cursor_clause = ""
    cursor_params: list[Any] = []
    if cursor and not expands_video_segments:
        cursor_clause, cursor_params = asset_cursor_clause(cursor, sort_by, sort_column, direction)
        if cursor_clause:
            offset = 0

    if expands_video_segments:
        rows = conn.execute(
            f"""
            SELECT a.*, r.display_name AS root_name
            FROM assets a
            JOIN library_roots r ON r.root_id = a.root_id
            {joins}
            {where}
            ORDER BY {order_by}
            """,
            params,
        ).fetchall()
        items: list[AssetPublic] = []
        for row in rows:
            if row["media_type"] == "video":
                video_items = public_video_keyframe_assets(
                    conn,
                    row,
                    model_id=model_id,
                    qdrant_collection=qdrant_collection,
                    public_asset=public_asset,
                )
                items.extend(video_items or [public_asset(row)])
            else:
                items.append(public_asset(row))
        total = len(items)
        return {"items": items[offset : offset + page_size], "total": total, "page": page, "page_size": page_size}

    total = None
    if not has_listing_view and can_use_folder_count_cache(
        query=filters.query,
        media_type=filters.media_type,
        tag=filters.tag,
        camera_make=filters.camera_make,
        camera_model=filters.camera_model,
        lens_model=filters.lens_model,
        shot_from=filters.shot_from,
        shot_to=filters.shot_to,
        file_format=filters.file_format,
        camera_model_include=filters.camera_model_include,
        camera_model_exclude=filters.camera_model_exclude,
        lens_model_include=filters.lens_model_include,
        lens_model_exclude=filters.lens_model_exclude,
        file_format_include=filters.file_format_include,
        file_format_exclude=filters.file_format_exclude,
        shot_year_include=filters.shot_year_include,
        shot_year_exclude=filters.shot_year_exclude,
        shot_month_include=filters.shot_month_include,
        shot_month_exclude=filters.shot_month_exclude,
        shot_day_include=filters.shot_day_include,
        shot_day_exclude=filters.shot_day_exclude,
        is_raw=filters.is_raw,
        scan_status=filters.scan_status,
        root_id=filters.root_id,
    ):
        total = cached_folder_asset_count(conn, filters.root_id, filters.folder_path, normalized_media_types)
    if total is None:
        total = conn.execute(
            f"SELECT COUNT(*) AS count FROM assets a JOIN library_roots r ON r.root_id = a.root_id {joins} {where}",
            params,
        ).fetchone()["count"]

    rows = conn.execute(
        f"""
        SELECT a.*, r.display_name AS root_name
        FROM assets a
        JOIN library_roots r ON r.root_id = a.root_id
        {joins}
        {where}
        {cursor_clause}
        ORDER BY {order_by}
        LIMIT ? OFFSET ?
        """,
        (*params, *cursor_params, page_size, offset),
    ).fetchall()
    return {
        "items": [public_asset(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "next_cursor": asset_cursor_token(rows[-1], sort_by) if len(rows) == page_size else None,
    }


def public_video_keyframe_assets(
    conn,
    asset_row,
    *,
    model_id: str,
    qdrant_collection: str,
    public_asset: PublicAssetFormatter,
) -> list[AssetPublic]:
    rows = conn.execute(
        """
        SELECT s.segment_id, s.segment_type, s.locator_json, s.ordinal,
               e.status AS embedding_status,
               e.model_id
        FROM segments s
        JOIN derived_artifacts d
          ON d.segment_id=s.segment_id
         AND d.artifact_type='video_keyframe'
        LEFT JOIN embeddings e
          ON e.segment_id=s.segment_id
         AND e.model_id=?
         AND e.qdrant_collection=?
         AND e.status='active'
        WHERE s.asset_id=?
          AND s.segment_type='video_keyframe'
          AND s.status='active'
        ORDER BY s.ordinal ASC, s.created_at ASC
        """,
        (model_id, qdrant_collection, asset_row["asset_id"]),
    ).fetchall()
    items: list[AssetPublic] = []
    has_multiple_segments = len(rows) > 1
    for row in rows:
        asset = public_asset(asset_row)
        try:
            locator = json.loads(row["locator_json"] or "{}")
        except Exception:
            locator = {}
        asset["segment_id"] = row["segment_id"]
        asset["segment_type"] = "video_keyframe"
        asset["shot_index"] = locator.get("shot_index", locator.get("segment_index", row["ordinal"]))
        asset["start_ms"] = locator.get("start_ms")
        asset["end_ms"] = locator.get("end_ms")
        asset["keyframe_ms"] = locator.get("keyframe_ms")
        asset["embedding_status"] = "indexed" if row["embedding_status"] == "active" else "missing"
        asset["embedding_model_id"] = row["model_id"] if row["embedding_status"] == "active" else None
        if has_multiple_segments:
            asset["segment_label"] = format_segment_label(asset.get("shot_index"), asset.get("start_ms"), asset.get("end_ms"))
        items.append(asset)
    return items


def metadata_facets(
    conn,
    *,
    root_id: str | None = None,
    folder_path: str | None = None,
    media_types: list[str] | None = None,
) -> MetadataFacets:
    clauses = ["r.status='active'", *non_system_asset_clauses("a")]
    params: list[Any] = []
    selected_media_types = [item for item in (media_types or []) if item in {"image", "video"}]
    if selected_media_types:
        placeholders = ",".join("?" for _ in selected_media_types)
        clauses.append(f"a.media_type IN ({placeholders})")
        params.extend(selected_media_types)
    if root_id:
        clauses.append("a.root_id=?")
        params.append(root_id)
    normalized_folder = normalize_folder_path(folder_path)
    if normalized_folder:
        folder_clause, folder_values = folder_range_condition("a.relative_path", normalized_folder)
        clauses.append(folder_clause)
        params.extend(folder_values)
    cached = cached_folder_facets(conn, root_id, normalized_folder, selected_media_types)
    if cached is not None:
        return cached
    return {
        "camera_makes": facet(conn, "camera_make", clauses, params),
        "camera_models": facet(conn, "camera_model", clauses, params),
        "lens_models": facet(conn, "lens_model", clauses, params),
        "file_formats": facet(conn, "file_format", clauses, params),
        "scan_statuses": facet(conn, "scan_status", clauses, params),
        "shot_years": shot_date_facet(conn, "year", clauses, params),
        "shot_months": shot_date_facet(conn, "month", clauses, params),
        "shot_days": shot_date_facet(conn, "day", clauses, params),
    }
