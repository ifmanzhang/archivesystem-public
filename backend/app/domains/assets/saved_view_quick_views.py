from __future__ import annotations

from datetime import datetime, timedelta, timezone

from backend.app.domains.assets.asset_listing_query import AssetFilterQuery, build_asset_filter_scope
from backend.app.domains.assets.metadata_status import normal_exif_sql
from backend.app.domains.thumbnails.derivatives import CURRENT_THUMBNAIL_GENERATION_METHODS
from backend.app.media_types import RAW_EXTENSIONS
from backend.app.dtos.saved_views import QuickViewDto, QuickViewScopeDto


BUILTIN_QUICK_VIEWS: dict[str, QuickViewDto] = {
    "recent_imports": {
        "quick_view_id": "recent_imports",
        "name": "Recent imports",
        "description": "Assets created in the last 14 days.",
        "sort_by": "updated_at",
        "sort_dir": "desc",
    },
    "missing_thumbnails": {
        "quick_view_id": "missing_thumbnails",
        "name": "Missing thumbnails",
        "description": "Images without a current thumbnail artifact.",
        "sort_by": "updated_at",
        "sort_dir": "asc",
    },
    "missing_exif": {
        "quick_view_id": "missing_exif",
        "name": "RAW missing EXIF",
        "description": "Online RAW images without normal camera metadata.",
        "sort_by": "updated_at",
        "sort_dir": "asc",
    },
    "missing_vectors": {
        "quick_view_id": "missing_vectors",
        "name": "Missing vectors",
        "description": "Images without an active embedding for the current model.",
        "sort_by": "updated_at",
        "sort_dir": "asc",
    },
    "missing_files": {
        "quick_view_id": "missing_files",
        "name": "Missing files",
        "description": "Assets marked missing by scanner or relink checks.",
        "sort_by": "updated_at",
        "sort_dir": "desc",
    },
}


def list_builtin_quick_views() -> list[QuickViewDto]:
    return [dict(item) for item in BUILTIN_QUICK_VIEWS.values()]


def quick_view_definition(quick_view_id: str) -> QuickViewDto:
    try:
        return dict(BUILTIN_QUICK_VIEWS[quick_view_id])
    except KeyError as exc:
        raise ValueError(f"unsupported quick_view_id: {quick_view_id}") from exc


def build_quick_view_filter_scope(
    quick_view_id: str,
    *,
    filters: AssetFilterQuery | None = None,
    model_id: str,
    qdrant_collection: str,
    now: datetime | str | None = None,
) -> QuickViewScopeDto:
    definition = quick_view_definition(quick_view_id)
    scope = build_asset_filter_scope(filters or AssetFilterQuery())
    clauses = list(scope["clauses"])
    params = list(scope["params"])
    joins = scope["joins"]

    if quick_view_id == "recent_imports":
        clauses.append("datetime(a.created_at) >= datetime(?)")
        params.append(_timestamp(_as_datetime(now) - timedelta(days=14)))
    elif quick_view_id == "missing_thumbnails":
        methods = sorted(CURRENT_THUMBNAIL_GENERATION_METHODS)
        placeholders = ",".join("?" for _ in methods)
        clauses.append("a.media_type='image'")
        clauses.append(
            f"""
            NOT EXISTS (
              SELECT 1
              FROM derived_artifacts thumb
              WHERE thumb.asset_id = a.asset_id
                AND thumb.artifact_type IN ('thumbnail', 'thumbnail_jpeg')
                AND COALESCE(thumb.generation_method, '') IN ({placeholders})
            )
            """
        )
        params.extend(methods)
    elif quick_view_id == "missing_exif":
        raw_formats = sorted(ext.lstrip(".") for ext in RAW_EXTENSIONS)
        placeholders = ",".join("?" for _ in raw_formats)
        clauses.append("a.file_status='online'")
        clauses.append("a.media_type='image'")
        clauses.append(f"lower(a.file_format) IN ({placeholders})")
        params.extend(raw_formats)
        clauses.append(f"NOT {normal_exif_sql('a')}")
    elif quick_view_id == "missing_vectors":
        clauses.append("a.media_type='image'")
        clauses.append(
            """
            NOT EXISTS (
              SELECT 1
              FROM segments s
              JOIN embeddings e ON e.segment_id = s.segment_id
              WHERE s.asset_id = a.asset_id
                AND s.segment_type = 'image_primary'
                AND s.locator_json = '{"role":"primary"}'
                AND e.model_id = ?
                AND e.qdrant_collection = ?
                AND e.content_signature = a.content_signature
                AND e.status = 'active'
            )
            """
        )
        params.extend([model_id, qdrant_collection])
    elif quick_view_id == "missing_files":
        clauses.append("a.file_status='missing'")
    else:
        raise ValueError(f"unsupported quick_view_id: {quick_view_id}")

    return {
        "clauses": clauses,
        "params": params,
        "joins": joins,
        "normalized_media_types": list(scope["normalized_media_types"]),
        "sort_by": definition["sort_by"],
        "sort_dir": definition["sort_dir"],
    }


def _as_datetime(value: datetime | str | None) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value.strip():
        text = value.strip().replace("Z", "+00:00")
        try:
            return datetime.fromisoformat(text)
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def _timestamp(value: datetime) -> str:
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value.strftime("%Y-%m-%d %H:%M:%S")
