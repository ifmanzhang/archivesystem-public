from __future__ import annotations

from typing import Any

from backend.app.infrastructure.sqlite.database import rows_to_dicts
from backend.app.dtos.storage import StorageHealthDto, StorageReconcileDto, StorageSummaryDto
from backend.app.core.path_utils import normalize_folder_path
from backend.app.domains.storage.storage_maintenance import database_stats, job_item_stats, legacy_video_proxy_stats
from backend.app.domains.storage.storage_repository import StorageRepository


def temp_video_proxy_stats(settings) -> tuple[int, int]:
    orphan_temp_proxy_folders = 0
    orphan_temp_proxy_bytes = 0
    for temp_proxy_root in (settings.temp_dir / "video_proxies", settings.temp_dir / "video_proxy_work"):
        if not temp_proxy_root.exists():
            continue
        for child in temp_proxy_root.iterdir():
            if not child.is_dir():
                continue
            orphan_temp_proxy_folders += 1
            for item in child.rglob("*"):
                try:
                    if item.is_file():
                        orphan_temp_proxy_bytes += item.stat().st_size
                except OSError:
                    continue
    return orphan_temp_proxy_folders, orphan_temp_proxy_bytes


def storage_health(
    settings,
    conn,
    *,
    model_id: str,
    qdrant_collection: str,
    root_id: str | None = None,
    folder_path: str | None = None,
) -> StorageHealthDto:
    orphan_temp_proxy_folders, orphan_temp_proxy_bytes = temp_video_proxy_stats(settings)
    legacy_proxy_files, legacy_proxy_bytes = legacy_video_proxy_stats(settings, conn)
    db_stats = database_stats(settings, conn)
    scan_item_stats = job_item_stats(conn)
    repository = StorageRepository(conn)
    where_sql, params = repository.scoped_asset_where(root_id=root_id, folder_path=folder_path)
    asset_row = repository.asset_health_row(where_sql, params)
    thumbnail_row = repository.thumbnail_health_row(where_sql, params)
    preview_row = repository.full_preview_health_row(where_sql, params)
    embedding_row = repository.embedding_health_row(where_sql, params, model_id=model_id, qdrant_collection=qdrant_collection)
    images = int(asset_row["images"] or 0)
    thumbnails = int(thumbnail_row["thumbnails"] or 0)
    embeddings = int(embedding_row["embeddings"] or 0)
    return {
        "root_id": root_id,
        "folder_path": (folder_path or "").replace("\\", "/").strip("/"),
        "assets": int(asset_row["assets"] or 0),
        "images": images,
        "missing_files": int(asset_row["missing_files"] or 0),
        "failed_assets": int(asset_row["failed_assets"] or 0),
        "thumbnails": thumbnails,
        "missing_thumbnails": max(0, images - thumbnails),
        "thumbnail_raw_embedded": int(thumbnail_row["raw_embedded"] or 0),
        "thumbnail_raw_decoded": int(thumbnail_row["raw_decoded"] or 0),
        "full_previews": int(preview_row["full_previews"] or 0),
        "embeddings": embeddings,
        "missing_embeddings": max(0, images - embeddings),
        "missing_vectors": int(embedding_row["missing_vectors"] or 0),
        "model_id": model_id,
        "qdrant_collection": qdrant_collection,
        "orphan_temp_video_proxy_folders": orphan_temp_proxy_folders,
        "orphan_temp_video_proxy_bytes": orphan_temp_proxy_bytes,
        "legacy_video_proxy_files": legacy_proxy_files,
        "legacy_video_proxy_bytes": legacy_proxy_bytes,
        "database": db_stats,
        "job_items": scan_item_stats,
    }


def storage_summary(conn, *, root_id: str | None = None, folder_path: str | None = None) -> StorageSummaryDto:
    repository = StorageRepository(conn)
    where_sql, params = repository.scoped_asset_where(root_id=root_id, folder_path=folder_path, include_removed_roots=True)
    artifact_rows = repository.artifact_summary_rows(where_sql, params)
    artifact_summary = {
        "thumbnails": {"files": 0, "bytes": 0, "assets": 0, "last_generated_at": None},
        "full_previews": {"files": 0, "bytes": 0, "assets": 0, "last_generated_at": None},
        "adjusted_previews": {"files": 0, "bytes": 0, "assets": 0, "last_generated_at": None},
        "video_proxies": {"files": 0, "bytes": 0, "assets": 0, "last_generated_at": None},
        "video_keyframes": {"files": 0, "bytes": 0, "assets": 0, "last_generated_at": None},
    }
    for row in artifact_rows:
        key = row["artifact_type"]
        if key not in artifact_summary:
            continue
        artifact_summary[key] = {
            "files": row["file_count"],
            "bytes": row["size_bytes"],
            "assets": row["asset_count"],
            "last_generated_at": row["last_generated_at"],
        }
    embedding = repository.embedding_summary_row(where_sql, params)
    historical_jobs = repository.historical_job_count(root_id)
    return {
        "root_id": root_id,
        "folder_path": normalize_folder_path(folder_path),
        "artifacts": artifact_summary,
        "embeddings": {
            "points": embedding["point_count"] if embedding else 0,
            "assets": embedding["asset_count"] if embedding else 0,
            "last_generated_at": embedding["last_generated_at"] if embedding else None,
        },
        "scan_jobs": {"historical": historical_jobs},
    }


def storage_reconcile(conn, vector_store, *, qdrant_collection: str, verify_vectors: bool = False, limit: int = 10000) -> StorageReconcileDto:
    collections_error = None
    try:
        qdrant_collections = vector_store.list_collections()
    except Exception as exc:
        qdrant_collections = []
        collections_error = str(exc)
    sqlite_rows = rows_to_dicts(
        conn.execute(
            """
            SELECT qdrant_collection, status, COUNT(*) AS count
            FROM embeddings
            GROUP BY qdrant_collection, status
            ORDER BY qdrant_collection, status
            """
        ).fetchall()
    )
    sqlite_active_by_collection: dict[str, int] = {}
    referenced_collections: set[str] = {qdrant_collection}
    for row in sqlite_rows:
        collection = row["qdrant_collection"]
        referenced_collections.add(collection)
        if row["status"] == "active":
            sqlite_active_by_collection[collection] = int(row["count"] or 0)

    collection_counts: dict[str, int | None] = {}
    collection_count_errors: dict[str, str] = {}
    for collection in qdrant_collections:
        try:
            count_fn = getattr(vector_store, "collection_point_count", None)
            collection_counts[collection] = int(count_fn(collection)) if callable(count_fn) else None
        except Exception as exc:
            collection_counts[collection] = None
            collection_count_errors[collection] = str(exc)

    orphan_collections = [item for item in qdrant_collections if item not in referenced_collections]
    orphan_point_estimates: dict[str, int] = {}
    for collection, qdrant_count in collection_counts.items():
        if qdrant_count is None:
            continue
        sqlite_count = sqlite_active_by_collection.get(collection, 0)
        if collection in orphan_collections or qdrant_count > sqlite_count:
            orphan_point_estimates[collection] = max(0, qdrant_count - sqlite_count)

    missing_points = 0
    checked_points = 0
    missing_samples: list[str] = []
    if verify_vectors:
        rows = conn.execute(
            """
            SELECT embedding_id, qdrant_collection
            FROM embeddings
            WHERE status='active'
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (max(1, min(limit, 100000)),),
        ).fetchall()
        by_collection: dict[str, list[str]] = {}
        for row in rows:
            by_collection.setdefault(row["qdrant_collection"], []).append(row["embedding_id"])
        for collection, embedding_ids in by_collection.items():
            for index in range(0, len(embedding_ids), 256):
                batch = embedding_ids[index : index + 256]
                existing = vector_store.points_exist(collection, batch)
                checked_points += len(batch)
                missing = [embedding_id for embedding_id in batch if embedding_id not in existing]
                missing_points += len(missing)
                if len(missing_samples) < 20:
                    missing_samples.extend(missing[: 20 - len(missing_samples)])

    return {
        "sqlite_embeddings": sqlite_rows,
        "qdrant_collections": qdrant_collections,
        "qdrant_collection_counts": collection_counts,
        "qdrant_collection_errors": collection_count_errors,
        "qdrant_list_error": collections_error,
        "orphan_collections": orphan_collections,
        "orphan_point_estimates": orphan_point_estimates,
        "verify_vectors": verify_vectors,
        "checked_points": checked_points,
        "missing_points": missing_points,
        "missing_point_samples": missing_samples,
    }
