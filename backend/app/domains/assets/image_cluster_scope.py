from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
from typing import Any

from backend.app.domains.assets.asset_listing_query import AssetFilterQuery, build_asset_filter_scope
from backend.app.domains.assets.image_cluster_query_batches import iter_image_cluster_query_batches
from backend.app.domains.assets.image_cluster_similarity import DEFAULT_SIMILARITY_PRESET
from backend.app.domains.assets.saved_views import resolve_listing_view


DEFAULT_MISSING_VECTOR_POLICY = "skip"
DEFAULT_LARGE_SCOPE_POLICY = "degraded"
QUICK_VIEW_SCOPE_LABELS = {
    "recent_imports": "快捷视图：最近导入",
    "missing_thumbnails": "快捷视图：缺缩略图",
    "missing_exif": "快捷视图：缺 EXIF",
    "missing_vectors": "快捷视图：缺向量",
    "missing_files": "快捷视图：缺文件",
}


@dataclass(frozen=True)
class ImageClusterScopeRequest:
    root_id: str
    folder_path: str | None = None
    media_types: list[str] = field(default_factory=list)
    tag: str | None = None
    camera_model_include: list[str] = field(default_factory=list)
    camera_model_exclude: list[str] = field(default_factory=list)
    lens_model_include: list[str] = field(default_factory=list)
    lens_model_exclude: list[str] = field(default_factory=list)
    file_format_include: list[str] = field(default_factory=list)
    file_format_exclude: list[str] = field(default_factory=list)
    shot_year_include: list[str] = field(default_factory=list)
    shot_year_exclude: list[str] = field(default_factory=list)
    shot_month_include: list[str] = field(default_factory=list)
    shot_month_exclude: list[str] = field(default_factory=list)
    shot_day_include: list[str] = field(default_factory=list)
    shot_day_exclude: list[str] = field(default_factory=list)
    saved_view_id: str | None = None
    quick_view_id: str | None = None
    asset_ids: list[str] = field(default_factory=list)
    tightness: str = "standard"
    similarity_preset: str = DEFAULT_SIMILARITY_PRESET
    similarity_weights: dict[str, float] = field(default_factory=dict)
    missing_vector_policy: str = DEFAULT_MISSING_VECTOR_POLICY
    large_scope_policy: str = DEFAULT_LARGE_SCOPE_POLICY


def collect_image_cluster_scope(
    conn,
    request: ImageClusterScopeRequest,
    *,
    model_id: str,
    qdrant_collection: str,
) -> list[dict[str, Any]]:
    if request.asset_ids:
        return _collect_asset_id_scope(conn, request)

    filters = _listing_filters(request)
    if request.saved_view_id or request.quick_view_id:
        resolution = resolve_listing_view(
            conn,
            saved_view_id=request.saved_view_id,
            quick_view_id=request.quick_view_id,
            model_id=model_id,
            qdrant_collection=qdrant_collection,
            base_filters=filters,
        )
        if "scope" in resolution:
            scope = resolution["scope"]
        else:
            scope = build_asset_filter_scope(AssetFilterQuery.from_mapping(resolution["params"]))
    else:
        scope = build_asset_filter_scope(filters)

    clauses = list(scope["clauses"])
    params = list(scope["params"])
    clauses.extend(_image_cluster_base_clauses())
    rows = conn.execute(
        f"""
        SELECT a.*, r.display_name AS root_name
        FROM assets a
        JOIN library_roots r ON r.root_id = a.root_id
        {scope["joins"]}
        WHERE {" AND ".join(clauses)}
        ORDER BY lower(a.relative_path) ASC, a.asset_id ASC
        """,
        params,
    ).fetchall()
    return [dict(row) for row in rows]


def image_cluster_scope_hash(
    request: ImageClusterScopeRequest,
    assets: list[dict[str, Any]],
    *,
    model_id: str,
    qdrant_collection: str,
) -> str:
    payload = {
        "request": asdict(request),
        "model_id": model_id,
        "qdrant_collection": qdrant_collection,
        "assets": [
            {
                "asset_id": row.get("asset_id"),
                "content_signature": row.get("content_signature"),
            }
            for row in assets
        ],
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def image_cluster_scope_label(request: ImageClusterScopeRequest) -> str:
    if request.asset_ids:
        return f"当前搜索结果 {len(request.asset_ids)} 项"
    if request.folder_path:
        return request.folder_path
    if request.saved_view_id:
        return "保存视图"
    if request.quick_view_id:
        return QUICK_VIEW_SCOPE_LABELS.get(request.quick_view_id, "快捷视图")
    return "当前图库范围"


def _collect_asset_id_scope(conn, request: ImageClusterScopeRequest) -> list[dict[str, Any]]:
    ids = [str(asset_id).strip() for asset_id in request.asset_ids if str(asset_id).strip()]
    if not ids:
        return []
    rows: list[Any] = []
    for batch in iter_image_cluster_query_batches(list(dict.fromkeys(ids))):
        placeholders = ",".join("?" for _item in batch)
        clauses = [
            "r.status='active'",
            "a.root_id=?",
            f"a.asset_id IN ({placeholders})",
            *_image_cluster_base_clauses(),
        ]
        rows.extend(
            conn.execute(
                f"""
                SELECT a.*, r.display_name AS root_name
                FROM assets a
                JOIN library_roots r ON r.root_id = a.root_id
                WHERE {" AND ".join(clauses)}
                """,
                [request.root_id, *batch],
            ).fetchall()
        )
    order = {asset_id: index for index, asset_id in enumerate(ids)}
    return sorted([dict(row) for row in rows], key=lambda row: order.get(str(row["asset_id"]), len(order)))


def _image_cluster_base_clauses() -> list[str]:
    return [
        "a.media_type='image'",
        "a.file_status<>'missing'",
    ]


def _listing_filters(request: ImageClusterScopeRequest) -> AssetFilterQuery:
    return AssetFilterQuery(
        media_types=request.media_types,
        tag=request.tag,
        camera_model_include=request.camera_model_include,
        camera_model_exclude=request.camera_model_exclude,
        lens_model_include=request.lens_model_include,
        lens_model_exclude=request.lens_model_exclude,
        file_format_include=request.file_format_include,
        file_format_exclude=request.file_format_exclude,
        shot_year_include=request.shot_year_include,
        shot_year_exclude=request.shot_year_exclude,
        shot_month_include=request.shot_month_include,
        shot_month_exclude=request.shot_month_exclude,
        shot_day_include=request.shot_day_include,
        shot_day_exclude=request.shot_day_exclude,
        root_id=request.root_id,
        folder_path=request.folder_path,
    )
