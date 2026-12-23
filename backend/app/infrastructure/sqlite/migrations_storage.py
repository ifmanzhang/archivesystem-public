from __future__ import annotations

from .migration_utils import column_exists


def create_storage_indexes(conn) -> None:
    conn.execute("CREATE INDEX IF NOT EXISTS idx_derived_artifacts_type_asset ON derived_artifacts(artifact_type, asset_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_derived_artifacts_asset_type ON derived_artifacts(asset_id, artifact_type)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_derived_artifacts_segment ON derived_artifacts(segment_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_embeddings_current ON embeddings(model_id, qdrant_collection, status, content_signature)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_embeddings_asset_coverage ON embeddings(asset_id, model_id, qdrant_collection, status, content_signature)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_cleanup_plans_status ON cleanup_plans(status, expires_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_coverage_snapshots_scope ON coverage_snapshots(root_id, folder_path, media_types)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_import_preflight_plans_status ON import_preflight_plans(status, expires_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_import_preflight_items_plan_category ON import_preflight_items(plan_id, category)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_archive_package_plans_status ON archive_package_plans(status, expires_at)")
    create_folder_facets_indexes(conn)


def migrate_derived_artifact_export_metadata(conn) -> None:
    if not column_exists(conn, "derived_artifacts", "source_content_signature"):
        conn.execute("ALTER TABLE derived_artifacts ADD COLUMN source_content_signature TEXT")
    if not column_exists(conn, "derived_artifacts", "cache_version"):
        conn.execute("ALTER TABLE derived_artifacts ADD COLUMN cache_version TEXT")
    if not column_exists(conn, "derived_artifacts", "export_policy"):
        conn.execute("ALTER TABLE derived_artifacts ADD COLUMN export_policy TEXT NOT NULL DEFAULT 'rebuildable'")
    if not column_exists(conn, "derived_artifacts", "rebuildable"):
        conn.execute("ALTER TABLE derived_artifacts ADD COLUMN rebuildable INTEGER NOT NULL DEFAULT 1")
    conn.execute(
        """
        UPDATE derived_artifacts
        SET source_content_signature = (
              SELECT a.content_signature
              FROM assets a
              WHERE a.asset_id=derived_artifacts.asset_id
            )
        WHERE source_content_signature IS NULL
        """
    )
    conn.execute(
        """
        UPDATE derived_artifacts
        SET cache_version = COALESCE(generation_method, artifact_type)
        WHERE cache_version IS NULL OR cache_version=''
        """
    )
    conn.execute(
        """
        UPDATE derived_artifacts
        SET export_policy = 'rebuildable'
        WHERE export_policy IS NULL OR export_policy=''
        """
    )


def migrate_folder_facets_cache(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS folder_facets (
          root_id TEXT NOT NULL REFERENCES library_roots(root_id) ON DELETE CASCADE,
          folder_path TEXT NOT NULL,
          media_type TEXT NOT NULL,
          facet_type TEXT NOT NULL,
          facet_value TEXT NOT NULL,
          count INTEGER NOT NULL DEFAULT 0,
          updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          PRIMARY KEY(root_id, folder_path, media_type, facet_type, facet_value)
        )
        """
    )
    create_folder_facets_indexes(conn)


def migrate_archive_package_plans_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS archive_package_plans (
          plan_id TEXT PRIMARY KEY,
          plan_hash TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'pending',
          package_name TEXT NOT NULL,
          package_path TEXT NOT NULL,
          staging_path TEXT NOT NULL,
          encrypted INTEGER NOT NULL DEFAULT 0,
          encryption_mode TEXT NOT NULL DEFAULT 'none',
          totals_json TEXT NOT NULL,
          readiness_json TEXT NOT NULL,
          payload_json TEXT NOT NULL,
          expires_at TEXT NOT NULL,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          started_at TEXT,
          finished_at TEXT,
          report_path TEXT,
          error_message TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_archive_package_plans_status ON archive_package_plans(status, expires_at)")


def create_folder_facets_indexes(conn) -> None:
    conn.execute("CREATE INDEX IF NOT EXISTS idx_folder_facets_lookup ON folder_facets(root_id, folder_path, media_type, facet_type)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_folder_facets_value ON folder_facets(facet_type, facet_value)")


__all__ = [
    "create_folder_facets_indexes",
    "create_storage_indexes",
    "migrate_archive_package_plans_table",
    "migrate_derived_artifact_export_metadata",
    "migrate_folder_facets_cache",
]
