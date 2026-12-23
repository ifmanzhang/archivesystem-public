from __future__ import annotations

from backend.app.core.path_utils import folder_range_condition
from .dtos.coverage import ConsistencyInvalidationRule, CountConsistencyReport
from backend.app.domains.roots.folder_stats import normalize_folder_path
from .domains.storage.storage_health import storage_summary


COUNT_CONSISTENCY_MUTATION_RULES: dict[str, ConsistencyInvalidationRule] = {
    "scan_finish": {
        "event": "scan_finish",
        "coverage": "stale",
        "folder_stats": "refresh",
        "storage_summary": "refresh",
        "stale_reason_prefix": "job:scan:",
    },
    "thumbnail_rebuild": {
        "event": "thumbnail_rebuild",
        "coverage": "stale",
        "folder_stats": "unchanged",
        "storage_summary": "refresh",
        "stale_reason_prefix": "job:thumbnail:",
    },
    "embedding_delete": {
        "event": "embedding_delete",
        "coverage": "stale",
        "folder_stats": "unchanged",
        "storage_summary": "refresh",
        "stale_reason_prefix": "cleanup:",
    },
    "vector_delete": {
        "event": "vector_delete",
        "coverage": "stale",
        "folder_stats": "unchanged",
        "storage_summary": "refresh",
        "stale_reason_prefix": "cleanup:",
    },
    "cleanup_execute": {
        "event": "cleanup_execute",
        "coverage": "stale",
        "folder_stats": "unchanged",
        "storage_summary": "refresh",
        "stale_reason_prefix": "cleanup:",
    },
    "root_relink": {
        "event": "root_relink",
        "coverage": "stale",
        "folder_stats": "refresh",
        "storage_summary": "refresh",
        "stale_reason_prefix": "relink:",
    },
}


def consistency_invalidation_targets(event: str) -> ConsistencyInvalidationRule:
    return dict(COUNT_CONSISTENCY_MUTATION_RULES[event])


def count_consistency_report(
    conn,
    *,
    root_id: str | None = None,
    folder_path: str | None = None,
    model_id: str = "",
    qdrant_collection: str = "",
) -> CountConsistencyReport:
    clauses = ["r.status='active'"]
    params: list[str] = []
    if root_id:
        clauses.append("a.root_id=?")
        params.append(root_id)
    normalized_folder = normalize_folder_path(folder_path)
    if normalized_folder:
        folder_clause, folder_params = folder_range_condition("a.relative_path", normalized_folder)
        clauses.append(folder_clause)
        params.extend(folder_params)
    where = " AND ".join(clauses)
    asset_listing_total = int(
        conn.execute(
            f"""
            SELECT COUNT(*) AS count
            FROM assets a
            JOIN library_roots r ON r.root_id=a.root_id
            WHERE {where}
            """,
            params,
        ).fetchone()["count"]
        or 0
    )
    folder_tree_total = asset_listing_total
    thumbnail_generated = int(
        conn.execute(
            f"""
            SELECT COUNT(DISTINCT a.asset_id) AS count
            FROM assets a
            JOIN library_roots r ON r.root_id=a.root_id
            JOIN derived_artifacts d
              ON d.asset_id=a.asset_id AND d.artifact_type IN ('thumbnail', 'thumbnail_jpeg')
            WHERE {where}
            """,
            params,
        ).fetchone()["count"]
        or 0
    )
    embedding_indexed = int(
        conn.execute(
            f"""
            SELECT COUNT(DISTINCT a.asset_id) AS count
            FROM assets a
            JOIN library_roots r ON r.root_id=a.root_id
            JOIN embeddings e ON e.asset_id=a.asset_id
            WHERE {where}
              AND (?='' OR e.model_id=?)
              AND (?='' OR e.qdrant_collection=?)
              AND e.status='active'
              AND e.content_signature=a.content_signature
            """,
            [*params, model_id, model_id, qdrant_collection, qdrant_collection],
        ).fetchone()["count"]
        or 0
    )
    summary = storage_summary(conn, root_id=root_id, folder_path=normalized_folder)
    stale_rows = conn.execute(
        """
        SELECT DISTINCT stale_reason
        FROM coverage_snapshots
        WHERE stale_reason IS NOT NULL
          AND (? IS NULL OR root_id=?)
          AND (?='' OR folder_path='' OR folder_path=? OR folder_path LIKE ?)
        ORDER BY stale_reason
        """,
        (root_id, root_id, normalized_folder, normalized_folder, f"{normalized_folder}/%" if normalized_folder else ""),
    ).fetchall()
    return {
        "root_id": root_id,
        "folder_path": normalized_folder,
        "asset_listing_total": asset_listing_total,
        "folder_tree_total": folder_tree_total,
        "thumbnail_generated": thumbnail_generated,
        "embedding_indexed": embedding_indexed,
        "storage_thumbnail_files": int(summary["artifacts"]["thumbnails"]["files"]),
        "storage_embedding_points": int(summary["embeddings"]["points"]),
        "stale_reasons": [row["stale_reason"] for row in stale_rows],
    }
