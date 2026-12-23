from __future__ import annotations

from backend.app.core.config import Settings
from backend.app.core.path_utils import row_count
from backend.app.domains.assets.asset_listing_query import AssetFilterQuery
from backend.app.domains.assets.metadata_status import normal_exif_sql
from backend.app.domains.thumbnails.derivatives import CURRENT_THUMBNAIL_GENERATION_METHODS
from backend.app.dtos.coverage import EmbeddingCoverageDto, MetadataCoverageDto, ThumbnailCoverageDto
from backend.app.infrastructure.sqlite.database import connect_database, init_schema
from backend.app.maintenance.coverage_filters import coverage_filter_scope
from backend.app.maintenance.coverage_snapshots import (
    coverage_snapshot_key,
    mark_coverage_snapshots_stale,
    update_coverage_snapshot,
)


def embedding_coverage(
    settings: Settings,
    *,
    model_id: str,
    qdrant_collection: str,
    verify_embeddings,
    verify: bool = False,
    root_id: str | None = None,
    folder_path: str | None = None,
    media_types: list[str] | None = None,
    tag: str | None = None,
    camera_model_include: list[str] | None = None,
    camera_model_exclude: list[str] | None = None,
    lens_model_include: list[str] | None = None,
    lens_model_exclude: list[str] | None = None,
    file_format_include: list[str] | None = None,
    file_format_exclude: list[str] | None = None,
    shot_year_include: list[str] | None = None,
    shot_year_exclude: list[str] | None = None,
    shot_month_include: list[str] | None = None,
    shot_month_exclude: list[str] | None = None,
    shot_day_include: list[str] | None = None,
    shot_day_exclude: list[str] | None = None,
) -> EmbeddingCoverageDto:
    if verify:
        verify_embeddings(root_id=root_id, folder_path=folder_path)
    conn = connect_database(settings.db_path)
    init_schema(conn)
    try:
        scope = coverage_filter_scope(
            AssetFilterQuery(
                root_id=root_id,
                folder_path=folder_path,
                media_types=media_types,
                tag=tag,
                camera_model_include=camera_model_include,
                camera_model_exclude=camera_model_exclude,
                lens_model_include=lens_model_include,
                lens_model_exclude=lens_model_exclude,
                file_format_include=file_format_include,
                file_format_exclude=file_format_exclude,
                shot_year_include=shot_year_include,
                shot_year_exclude=shot_year_exclude,
                shot_month_include=shot_month_include,
                shot_month_exclude=shot_month_exclude,
                shot_day_include=shot_day_include,
                shot_day_exclude=shot_day_exclude,
            )
        )
        where = " AND ".join(scope["clauses"])
        params = scope["params"]
        joins = scope["joins"]
        selected_media_types = scope["normalized_media_types"]
        total = row_count(
            conn.execute(
                f"""
                SELECT COUNT(*) AS count
                FROM assets a
                JOIN library_roots r ON r.root_id = a.root_id
                {joins}
                WHERE {where}
                """,
                params,
            ).fetchone()
        )
        indexed_params = [*params, model_id, qdrant_collection]
        indexed = row_count(
            conn.execute(
                f"""
                SELECT COUNT(DISTINCT a.asset_id) AS count
                FROM assets a
                JOIN library_roots r ON r.root_id = a.root_id
                {joins}
                JOIN embeddings e ON e.asset_id = a.asset_id
                WHERE {where}
                  AND e.model_id=?
                  AND e.qdrant_collection=?
                  AND e.status='active'
                  AND e.content_signature=a.content_signature
                """,
                indexed_params,
            ).fetchone()
        )
        verified_at = str(conn.execute("SELECT CURRENT_TIMESTAMP AS now").fetchone()["now"]) if verify else None
        update_coverage_snapshot(
            conn,
            root_id=root_id,
            folder_path=folder_path,
            media_types=selected_media_types,
            model_id=model_id,
            qdrant_collection=qdrant_collection,
            total_count=total,
            embedding_fast=indexed,
            embedding_verified=indexed if verify else None,
            verified_at=verified_at,
            stale_reason=None,
        )
        conn.commit()
        return {
            "model_id": model_id,
            "qdrant_collection": qdrant_collection,
            "indexed_images": indexed,
            "total_images": total,
            "missing_images": max(0, total - indexed),
            "coverage_source": "verified" if verify else "sqlite",
            "verified_at": verified_at,
        }
    finally:
        conn.close()


def thumbnail_coverage(
    settings: Settings,
    *,
    model_id: str,
    qdrant_collection: str,
    thumbnail_artifact_is_readable,
    root_id: str | None = None,
    folder_path: str | None = None,
    media_types: list[str] | None = None,
    verify: bool = False,
    tag: str | None = None,
    camera_model_include: list[str] | None = None,
    camera_model_exclude: list[str] | None = None,
    lens_model_include: list[str] | None = None,
    lens_model_exclude: list[str] | None = None,
    file_format_include: list[str] | None = None,
    file_format_exclude: list[str] | None = None,
    shot_year_include: list[str] | None = None,
    shot_year_exclude: list[str] | None = None,
    shot_month_include: list[str] | None = None,
    shot_month_exclude: list[str] | None = None,
    shot_day_include: list[str] | None = None,
    shot_day_exclude: list[str] | None = None,
) -> ThumbnailCoverageDto:
    conn = connect_database(settings.db_path)
    init_schema(conn)
    try:
        scope = coverage_filter_scope(
            AssetFilterQuery(
                root_id=root_id,
                folder_path=folder_path,
                media_types=media_types,
                tag=tag,
                camera_model_include=camera_model_include,
                camera_model_exclude=camera_model_exclude,
                lens_model_include=lens_model_include,
                lens_model_exclude=lens_model_exclude,
                file_format_include=file_format_include,
                file_format_exclude=file_format_exclude,
                shot_year_include=shot_year_include,
                shot_year_exclude=shot_year_exclude,
                shot_month_include=shot_month_include,
                shot_month_exclude=shot_month_exclude,
                shot_day_include=shot_day_include,
                shot_day_exclude=shot_day_exclude,
            )
        )
        where = " AND ".join(scope["clauses"])
        params = scope["params"]
        joins = scope["joins"]
        selected_media_types = scope["normalized_media_types"]
        current_thumbnail_methods = sorted(CURRENT_THUMBNAIL_GENERATION_METHODS)
        method_placeholders = ",".join("?" for _ in current_thumbnail_methods)
        current_thumbnail_clause = f"COALESCE(d.generation_method, '') IN ({method_placeholders})"
        total = row_count(
            conn.execute(
                f"""
                SELECT COUNT(*) AS count
                FROM assets a
                JOIN library_roots r ON r.root_id = a.root_id
                {joins}
                WHERE {where}
                """,
                params,
            ).fetchone()
        )
        generated = row_count(
            conn.execute(
                f"""
                SELECT COUNT(DISTINCT a.asset_id) AS count
                FROM assets a
                JOIN library_roots r ON r.root_id = a.root_id
                {joins}
                JOIN derived_artifacts d
                  ON d.asset_id = a.asset_id AND d.artifact_type IN ('thumbnail', 'thumbnail_jpeg')
                WHERE {where} AND {current_thumbnail_clause}
                """,
                [*params, *current_thumbnail_methods],
            ).fetchone()
        )
        verified_at = None
        coverage_source = "sqlite"
        if verify:
            coverage_source = "verified"
            rows = conn.execute(
                f"""
                SELECT COALESCE(d.artifact_path, d.relative_path) AS thumbnail_path,
                       d.artifact_path,
                       d.relative_path,
                       d.generation_method,
                       r.sidecar_path
                FROM assets a
                JOIN library_roots r ON r.root_id = a.root_id
                {joins}
                JOIN derived_artifacts d
                  ON d.asset_id = a.asset_id AND d.artifact_type IN ('thumbnail', 'thumbnail_jpeg')
                WHERE {where} AND {current_thumbnail_clause}
                """,
                [*params, *current_thumbnail_methods],
            ).fetchall()
            generated = sum(1 for row in rows if thumbnail_artifact_is_readable(row))
            verified_at = str(conn.execute("SELECT CURRENT_TIMESTAMP AS now").fetchone()["now"])
        update_coverage_snapshot(
            conn,
            root_id=root_id,
            folder_path=folder_path,
            media_types=selected_media_types,
            model_id=model_id,
            qdrant_collection=qdrant_collection,
            total_count=total,
            thumbnail_fast=generated if not verify else None,
            thumbnail_verified=generated if verify else None,
            verified_at=verified_at,
            stale_reason=None,
        )
        conn.commit()
        return {
            "generated_images": generated,
            "total_images": total,
            "missing_images": max(0, total - generated),
            "coverage_source": coverage_source,
            "verified_at": verified_at,
        }
    finally:
        conn.close()


def metadata_coverage(
    settings: Settings,
    *,
    root_id: str | None = None,
    folder_path: str | None = None,
    media_types: list[str] | None = None,
    tag: str | None = None,
    camera_model_include: list[str] | None = None,
    camera_model_exclude: list[str] | None = None,
    lens_model_include: list[str] | None = None,
    lens_model_exclude: list[str] | None = None,
    file_format_include: list[str] | None = None,
    file_format_exclude: list[str] | None = None,
    shot_year_include: list[str] | None = None,
    shot_year_exclude: list[str] | None = None,
    shot_month_include: list[str] | None = None,
    shot_month_exclude: list[str] | None = None,
    shot_day_include: list[str] | None = None,
    shot_day_exclude: list[str] | None = None,
) -> MetadataCoverageDto:
    requested_media_types = {str(item).strip().lower() for item in media_types or [] if str(item).strip()}
    if requested_media_types and "image" not in requested_media_types:
        return {"read_images": 0, "total_images": 0, "missing_images": 0, "coverage_source": "sqlite", "verified_at": None}
    conn = connect_database(settings.db_path)
    init_schema(conn)
    try:
        scope = coverage_filter_scope(
            AssetFilterQuery(
                root_id=root_id,
                folder_path=folder_path,
                media_types=["image"],
                tag=tag,
                camera_model_include=camera_model_include,
                camera_model_exclude=camera_model_exclude,
                lens_model_include=lens_model_include,
                lens_model_exclude=lens_model_exclude,
                file_format_include=file_format_include,
                file_format_exclude=file_format_exclude,
                shot_year_include=shot_year_include,
                shot_year_exclude=shot_year_exclude,
                shot_month_include=shot_month_include,
                shot_month_exclude=shot_month_exclude,
                shot_day_include=shot_day_include,
                shot_day_exclude=shot_day_exclude,
            )
        )
        where = " AND ".join(scope["clauses"])
        params = scope["params"]
        joins = scope["joins"]
        total = row_count(
            conn.execute(
                f"""
                SELECT COUNT(*) AS count
                FROM assets a
                JOIN library_roots r ON r.root_id = a.root_id
                {joins}
                WHERE {where}
                """,
                params,
            ).fetchone()
        )
        read = row_count(
            conn.execute(
                f"""
                SELECT COUNT(*) AS count
                FROM assets a
                JOIN library_roots r ON r.root_id = a.root_id
                {joins}
                WHERE {where}
                  AND {normal_exif_sql("a")}
                """,
                params,
            ).fetchone()
        )
        return {
            "read_images": read,
            "total_images": total,
            "missing_images": max(0, total - read),
            "coverage_source": "sqlite",
            "verified_at": None,
        }
    finally:
        conn.close()
