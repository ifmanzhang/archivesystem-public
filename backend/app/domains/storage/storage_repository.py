from __future__ import annotations

from typing import Any

from backend.app.domains.assets.asset_query_utils import non_system_asset_clauses
from backend.app.domains.jobs.runtime.status import TERMINAL_JOB_STATUSES
from backend.app.infrastructure.sqlite.database import rows_to_dicts
from backend.app.dtos.storage import (
    StorageArtifactSummaryRow,
    StorageAssetHealthRow,
    StorageEmbeddingHealthRow,
    StorageEmbeddingSummaryRow,
    StorageFullPreviewHealthRow,
    StorageThumbnailHealthRow,
)
from backend.app.core.path_utils import folder_match_clause


class StorageRepository:
    # Query-only boundary for storage dashboards and cleanup previews.
    # Mutation and deletion decisions stay in storage_cleanup.py.
    def __init__(self, conn):
        self.conn = conn

    def scoped_asset_where(self, *, root_id: str | None = None, folder_path: str | None = None, include_removed_roots: bool = False):
        root_status = "r.status IN ('active', 'offline', 'removed')" if include_removed_roots else "r.status='active'"
        clauses = [root_status]
        if not include_removed_roots:
            clauses.extend(non_system_asset_clauses("a"))
        params: list[Any] = []
        if root_id:
            clauses.append("a.root_id=?")
            params.append(root_id)
        folder_clause, folder_params = folder_match_clause(folder_path)
        if folder_clause:
            clauses.append(folder_clause.removeprefix("AND "))
            params.extend(folder_params)
        return " AND ".join(clauses), params

    def asset_health_row(self, where_sql: str, params: list[Any]) -> StorageAssetHealthRow:
        return self.conn.execute(
            f"""
            SELECT COUNT(*) AS assets,
                   SUM(CASE WHEN a.media_type='image' THEN 1 ELSE 0 END) AS images,
                   SUM(CASE WHEN a.file_status='missing' THEN 1 ELSE 0 END) AS missing_files,
                   SUM(CASE WHEN a.scan_status='failed' THEN 1 ELSE 0 END) AS failed_assets
            FROM assets a
            JOIN library_roots r ON r.root_id=a.root_id
            WHERE {where_sql}
            """,
            params,
        ).fetchone()

    def thumbnail_health_row(self, where_sql: str, params: list[Any]) -> StorageThumbnailHealthRow:
        return self.conn.execute(
            f"""
            SELECT COUNT(DISTINCT a.asset_id) AS thumbnails,
                   SUM(CASE WHEN d.generation_method IN ('raw_embedded_preview', 'raw_embedded_preview_explicit_orientation_v3', 'raw_embedded_preview_explicit_orientation_v4', 'raw_embedded_preview_exif_oriented_v5') THEN 1 ELSE 0 END) AS raw_embedded,
                   SUM(CASE WHEN d.generation_method IN ('raw_full_decode', 'raw_full_decode_explicit_orientation_v3', 'raw_full_decode_rawpy_orientation_v4', 'raw_full_decode_rawpy_orientation_v5') THEN 1 ELSE 0 END) AS raw_decoded
            FROM assets a
            JOIN library_roots r ON r.root_id=a.root_id
            LEFT JOIN derived_artifacts d
              ON d.asset_id=a.asset_id AND d.artifact_type IN ('thumbnail', 'thumbnail_jpeg')
            WHERE {where_sql} AND a.media_type='image' AND d.artifact_id IS NOT NULL
            """,
            params,
        ).fetchone()

    def full_preview_health_row(self, where_sql: str, params: list[Any]) -> StorageFullPreviewHealthRow:
        return self.conn.execute(
            f"""
            SELECT COUNT(DISTINCT a.asset_id) AS full_previews
            FROM assets a
            JOIN library_roots r ON r.root_id=a.root_id
            JOIN derived_artifacts d
              ON d.asset_id=a.asset_id AND d.artifact_type='full_preview'
            WHERE {where_sql} AND a.media_type='image'
            """,
            params,
        ).fetchone()

    def embedding_health_row(
        self,
        where_sql: str,
        params: list[Any],
        *,
        model_id: str,
        qdrant_collection: str,
    ) -> StorageEmbeddingHealthRow:
        return self.conn.execute(
            f"""
            SELECT COUNT(DISTINCT a.asset_id) AS embeddings,
                   SUM(CASE WHEN e.status='missing_vector' THEN 1 ELSE 0 END) AS missing_vectors
            FROM assets a
            JOIN library_roots r ON r.root_id=a.root_id
            LEFT JOIN embeddings e
              ON e.asset_id=a.asset_id
             AND e.model_id=?
             AND e.qdrant_collection=?
             AND e.content_signature=a.content_signature
            WHERE {where_sql} AND a.media_type='image' AND e.embedding_id IS NOT NULL
            """,
            [model_id, qdrant_collection, *params],
        ).fetchone()

    def artifact_summary_rows(self, where_sql: str, params: list[Any]) -> list[StorageArtifactSummaryRow]:
        return rows_to_dicts(
            self.conn.execute(
                f"""
                SELECT _canonical_type AS artifact_type,
                       COUNT(*) AS file_count,
                       COALESCE(SUM(size_bytes), 0) AS size_bytes,
                       COUNT(DISTINCT asset_id) AS asset_count,
                       MAX(updated_at) AS last_generated_at
                FROM (
                  SELECT d.asset_id,
                         CASE
                           WHEN d.artifact_type IN ('thumbnail', 'thumbnail_jpeg') THEN 'thumbnails'
                           WHEN d.artifact_type IN ('full_preview', 'full_preview_jpeg') THEN 'full_previews'
                           WHEN d.artifact_type='adjusted_full_preview' THEN 'adjusted_previews'
                           WHEN d.artifact_type='video_proxy' THEN 'video_proxies'
                           WHEN d.artifact_type='video_keyframe' OR d.artifact_type LIKE 'video_keyframe:%' THEN 'video_keyframes'
                           ELSE d.artifact_type
                         END AS _canonical_type,
                         d.size_bytes,
                         COALESCE(d.updated_at, d.created_at) AS updated_at
                  FROM derived_artifacts d
                  JOIN assets a ON a.asset_id=d.asset_id
                  JOIN library_roots r ON r.root_id=a.root_id
                  WHERE {where_sql}
                )
                GROUP BY _canonical_type
                """,
                params,
            ).fetchall()
        )

    def embedding_summary_row(self, where_sql: str, params: list[Any]) -> StorageEmbeddingSummaryRow:
        return self.conn.execute(
            f"""
            SELECT COUNT(*) AS point_count,
                   COUNT(DISTINCT e.asset_id) AS asset_count,
                   MAX(e.updated_at) AS last_generated_at
            FROM embeddings e
            JOIN assets a ON a.asset_id=e.asset_id
            JOIN library_roots r ON r.root_id=a.root_id
            WHERE {where_sql} AND e.status='active'
            """,
            params,
        ).fetchone()

    def historical_job_count(self, root_id: str | None = None) -> int:
        statuses = tuple(sorted(TERMINAL_JOB_STATUSES))
        job_clauses = [f"status IN ({','.join('?' for _ in statuses)})"]
        job_params: list[Any] = list(statuses)
        if root_id:
            job_clauses.append("root_id=?")
            job_params.append(root_id)
        return int(
            self.conn.execute(
                f"SELECT COUNT(*) AS count FROM jobs WHERE {' AND '.join(job_clauses)}",
                job_params,
            ).fetchone()["count"]
        )
