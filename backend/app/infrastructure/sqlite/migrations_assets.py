from __future__ import annotations

from .migration_utils import column_exists


SHOT_DATE_BACKFILL_SQL = """
UPDATE assets
SET
  shot_date = CASE
    WHEN shot_at IS NULL OR shot_at='' OR length(shot_at) < 10 THEN NULL
    WHEN NOT (shot_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' OR shot_at GLOB '[0-9][0-9][0-9][0-9]:[0-9][0-9]:[0-9][0-9]*') THEN NULL
    ELSE replace(substr(shot_at, 1, 10), ':', '-')
  END,
  shot_year = CASE
    WHEN shot_at IS NULL OR shot_at='' OR length(shot_at) < 10 THEN NULL
    WHEN NOT (shot_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' OR shot_at GLOB '[0-9][0-9][0-9][0-9]:[0-9][0-9]:[0-9][0-9]*') THEN NULL
    ELSE substr(shot_at, 1, 4)
  END,
  shot_month = CASE
    WHEN shot_at IS NULL OR shot_at='' OR length(shot_at) < 10 THEN NULL
    WHEN NOT (shot_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' OR shot_at GLOB '[0-9][0-9][0-9][0-9]:[0-9][0-9]:[0-9][0-9]*') THEN NULL
    ELSE substr(shot_at, 6, 2)
  END,
  shot_day = CASE
    WHEN shot_at IS NULL OR shot_at='' OR length(shot_at) < 10 THEN NULL
    WHEN NOT (shot_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' OR shot_at GLOB '[0-9][0-9][0-9][0-9]:[0-9][0-9]:[0-9][0-9]*') THEN NULL
    ELSE substr(shot_at, 9, 2)
  END
WHERE shot_at IS NOT NULL
"""


def migrate_asset_shot_date_columns(conn) -> None:
    for column in ("shot_date", "shot_year", "shot_month", "shot_day"):
        if not column_exists(conn, "assets", column):
            conn.execute(f"ALTER TABLE assets ADD COLUMN {column} TEXT")
    conn.execute(SHOT_DATE_BACKFILL_SQL)
    create_asset_shot_date_triggers(conn)


def create_asset_shot_date_triggers(conn) -> None:
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_assets_shot_date_after_insert
        AFTER INSERT ON assets
        FOR EACH ROW
        BEGIN
          UPDATE assets
          SET
            shot_date = CASE
              WHEN NEW.shot_at IS NULL OR NEW.shot_at='' OR length(NEW.shot_at) < 10 THEN NULL
              WHEN NOT (NEW.shot_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' OR NEW.shot_at GLOB '[0-9][0-9][0-9][0-9]:[0-9][0-9]:[0-9][0-9]*') THEN NULL
              ELSE replace(substr(NEW.shot_at, 1, 10), ':', '-')
            END,
            shot_year = CASE
              WHEN NEW.shot_at IS NULL OR NEW.shot_at='' OR length(NEW.shot_at) < 10 THEN NULL
              WHEN NOT (NEW.shot_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' OR NEW.shot_at GLOB '[0-9][0-9][0-9][0-9]:[0-9][0-9]:[0-9][0-9]*') THEN NULL
              ELSE substr(NEW.shot_at, 1, 4)
            END,
            shot_month = CASE
              WHEN NEW.shot_at IS NULL OR NEW.shot_at='' OR length(NEW.shot_at) < 10 THEN NULL
              WHEN NOT (NEW.shot_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' OR NEW.shot_at GLOB '[0-9][0-9][0-9][0-9]:[0-9][0-9]:[0-9][0-9]*') THEN NULL
              ELSE substr(NEW.shot_at, 6, 2)
            END,
            shot_day = CASE
              WHEN NEW.shot_at IS NULL OR NEW.shot_at='' OR length(NEW.shot_at) < 10 THEN NULL
              WHEN NOT (NEW.shot_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' OR NEW.shot_at GLOB '[0-9][0-9][0-9][0-9]:[0-9][0-9]:[0-9][0-9]*') THEN NULL
              ELSE substr(NEW.shot_at, 9, 2)
            END
          WHERE asset_id=NEW.asset_id;
        END
        """
    )
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_assets_shot_date_after_update
        AFTER UPDATE OF shot_at ON assets
        FOR EACH ROW
        BEGIN
          UPDATE assets
          SET
            shot_date = CASE
              WHEN NEW.shot_at IS NULL OR NEW.shot_at='' OR length(NEW.shot_at) < 10 THEN NULL
              WHEN NOT (NEW.shot_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' OR NEW.shot_at GLOB '[0-9][0-9][0-9][0-9]:[0-9][0-9]:[0-9][0-9]*') THEN NULL
              ELSE replace(substr(NEW.shot_at, 1, 10), ':', '-')
            END,
            shot_year = CASE
              WHEN NEW.shot_at IS NULL OR NEW.shot_at='' OR length(NEW.shot_at) < 10 THEN NULL
              WHEN NOT (NEW.shot_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' OR NEW.shot_at GLOB '[0-9][0-9][0-9][0-9]:[0-9][0-9]:[0-9][0-9]*') THEN NULL
              ELSE substr(NEW.shot_at, 1, 4)
            END,
            shot_month = CASE
              WHEN NEW.shot_at IS NULL OR NEW.shot_at='' OR length(NEW.shot_at) < 10 THEN NULL
              WHEN NOT (NEW.shot_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' OR NEW.shot_at GLOB '[0-9][0-9][0-9][0-9]:[0-9][0-9]:[0-9][0-9]*') THEN NULL
              ELSE substr(NEW.shot_at, 6, 2)
            END,
            shot_day = CASE
              WHEN NEW.shot_at IS NULL OR NEW.shot_at='' OR length(NEW.shot_at) < 10 THEN NULL
              WHEN NOT (NEW.shot_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' OR NEW.shot_at GLOB '[0-9][0-9][0-9][0-9]:[0-9][0-9]:[0-9][0-9]*') THEN NULL
              ELSE substr(NEW.shot_at, 9, 2)
            END
          WHERE asset_id=NEW.asset_id;
        END
        """
    )


def migrate_asset_adjustments_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS asset_adjustments (
          asset_id TEXT PRIMARY KEY REFERENCES assets(asset_id) ON DELETE CASCADE,
          adjustment_json TEXT NOT NULL,
          version INTEGER NOT NULL DEFAULT 1,
          updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


def migrate_saved_views_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS saved_views (
          saved_view_id TEXT PRIMARY KEY,
          name TEXT NOT NULL,
          kind TEXT NOT NULL CHECK(kind IN ('saved_search', 'smart_view')),
          query_json TEXT NOT NULL DEFAULT '{}',
          sort_by TEXT NOT NULL DEFAULT 'updated_at',
          sort_dir TEXT NOT NULL DEFAULT 'desc',
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_saved_views_kind_updated
        ON saved_views(kind, updated_at DESC)
        """
    )


def migrate_adjustment_presets_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS adjustment_presets (
          preset_id TEXT PRIMARY KEY,
          name TEXT NOT NULL UNIQUE,
          adjustment_json TEXT NOT NULL,
          version INTEGER NOT NULL DEFAULT 2,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


def drop_duplicate_asset_root_path_indexes(conn) -> None:
    conn.execute("DROP INDEX IF EXISTS idx_assets_root_path")
    conn.execute("DROP INDEX IF EXISTS idx_assets_root_relative")


def create_asset_indexes(conn) -> None:
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_media_type ON assets(media_type)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_updated_at ON assets(updated_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_file_status ON assets(root_id, file_status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_root_media_updated ON assets(root_id, media_type, updated_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_root_format ON assets(root_id, file_format)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_root_status ON assets(root_id, scan_status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_root_media_camera_make ON assets(root_id, media_type, camera_make)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_root_media_camera_model ON assets(root_id, media_type, camera_model)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_root_media_lens_model ON assets(root_id, media_type, lens_model)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_root_media_format ON assets(root_id, media_type, file_format)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_root_media_status ON assets(root_id, media_type, scan_status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_shot_at ON assets(shot_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_root_media_shot_date ON assets(root_id, media_type, shot_date)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_root_media_shot_year ON assets(root_id, media_type, shot_year)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_root_media_shot_month ON assets(root_id, media_type, shot_month)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_root_media_shot_day ON assets(root_id, media_type, shot_day)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_size_bytes ON assets(size_bytes)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_root_media_relative ON assets(root_id, media_type, relative_path)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_asset_tags_tag ON asset_tags(tag)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_asset_folders_root_parent ON asset_folders(root_id, parent_path)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_collection_items_asset ON collection_items(asset_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_image_cluster_runs_scope ON image_cluster_runs(root_id, scope_hash, settings_hash)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_image_cluster_runs_job ON image_cluster_runs(job_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_image_cluster_runs_generated ON image_cluster_runs(generated_at DESC)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_image_cluster_groups_status ON image_cluster_groups(run_id, status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_image_cluster_groups_canonical ON image_cluster_groups(canonical_group_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_image_cluster_groups_representative ON image_cluster_groups(representative_asset_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_image_cluster_members_asset ON image_cluster_members(asset_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_image_cluster_members_rank ON image_cluster_members(group_id, rank)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_image_cluster_edges_rank ON image_cluster_edges(group_id, rank)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_image_cluster_edges_pair ON image_cluster_edges(source_asset_id, target_asset_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_image_cluster_map_nodes_group ON image_cluster_map_nodes(run_id, group_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_image_cluster_map_nodes_role ON image_cluster_map_nodes(run_id, role, rank)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_image_cluster_map_edges_group ON image_cluster_map_edges(run_id, group_id, rank)")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_image_cluster_decisions_target "
        "ON image_cluster_decisions(root_id, target_type, target_key, created_at DESC)"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_image_cluster_decisions_run ON image_cluster_decisions(run_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_image_cluster_decisions_decision ON image_cluster_decisions(decision)")


__all__ = [
    "create_asset_indexes",
    "create_asset_shot_date_triggers",
    "drop_duplicate_asset_root_path_indexes",
    "migrate_asset_adjustments_table",
    "migrate_adjustment_presets_table",
    "migrate_asset_shot_date_columns",
    "migrate_saved_views_table",
]
