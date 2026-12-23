from __future__ import annotations

from .migration_utils import column_exists, table_exists


def migrate_legacy_schema(conn) -> None:
    if not column_exists(conn, "assets", "scan_error"):
        conn.execute("ALTER TABLE assets ADD COLUMN scan_error TEXT")
    if table_exists(conn, "scan_jobs"):
        if not column_exists(conn, "scan_jobs", "failed_files"):
            conn.execute("ALTER TABLE scan_jobs ADD COLUMN failed_files INTEGER NOT NULL DEFAULT 0")
        if not column_exists(conn, "scan_jobs", "job_type"):
            conn.execute("ALTER TABLE scan_jobs ADD COLUMN job_type TEXT NOT NULL DEFAULT 'scan'")
        if not column_exists(conn, "scan_jobs", "scan_phase"):
            conn.execute("ALTER TABLE scan_jobs ADD COLUMN scan_phase TEXT NOT NULL DEFAULT 'processing'")
        if not column_exists(conn, "scan_jobs", "progress_json"):
            conn.execute("ALTER TABLE scan_jobs ADD COLUMN progress_json TEXT")
        if not column_exists(conn, "scan_jobs", "paused_at"):
            conn.execute("ALTER TABLE scan_jobs ADD COLUMN paused_at TEXT")
        if not column_exists(conn, "scan_jobs", "last_heartbeat_at"):
            conn.execute("ALTER TABLE scan_jobs ADD COLUMN last_heartbeat_at TEXT")
    if not column_exists(conn, "library_roots", "previous_root_path"):
        conn.execute("ALTER TABLE library_roots ADD COLUMN previous_root_path TEXT")
    if not column_exists(conn, "library_roots", "last_seen_at"):
        conn.execute("ALTER TABLE library_roots ADD COLUMN last_seen_at TEXT")
    if not column_exists(conn, "library_roots", "offline_since"):
        conn.execute("ALTER TABLE library_roots ADD COLUMN offline_since TEXT")
    if not column_exists(conn, "assets", "file_status"):
        conn.execute("ALTER TABLE assets ADD COLUMN file_status TEXT NOT NULL DEFAULT 'online'")
    if not column_exists(conn, "assets", "previous_relative_path"):
        conn.execute("ALTER TABLE assets ADD COLUMN previous_relative_path TEXT")
    if not column_exists(conn, "assets", "missing_since"):
        conn.execute("ALTER TABLE assets ADD COLUMN missing_since TEXT")
    if not column_exists(conn, "assets", "last_seen_at"):
        conn.execute("ALTER TABLE assets ADD COLUMN last_seen_at TEXT")
    if not column_exists(conn, "asset_folders", "image_count"):
        conn.execute("ALTER TABLE asset_folders ADD COLUMN image_count INTEGER NOT NULL DEFAULT 0")
    if not column_exists(conn, "asset_folders", "video_count"):
        conn.execute("ALTER TABLE asset_folders ADD COLUMN video_count INTEGER NOT NULL DEFAULT 0")
    for column in (
        "format_counts_json",
        "camera_make_counts_json",
        "camera_model_counts_json",
        "lens_model_counts_json",
        "shot_year_counts_json",
        "shot_month_counts_json",
        "shot_day_counts_json",
    ):
        if not column_exists(conn, "asset_folders", column):
            conn.execute(f"ALTER TABLE asset_folders ADD COLUMN {column} TEXT")
    if not column_exists(conn, "derived_artifacts", "artifact_path"):
        conn.execute("ALTER TABLE derived_artifacts ADD COLUMN artifact_path TEXT")
        conn.execute("UPDATE derived_artifacts SET artifact_path=relative_path WHERE artifact_path IS NULL")
    if not column_exists(conn, "derived_artifacts", "legacy_path"):
        conn.execute("ALTER TABLE derived_artifacts ADD COLUMN legacy_path TEXT")
    if not column_exists(conn, "derived_artifacts", "generation_method"):
        conn.execute("ALTER TABLE derived_artifacts ADD COLUMN generation_method TEXT")
    if not column_exists(conn, "derived_artifacts", "error_message"):
        conn.execute("ALTER TABLE derived_artifacts ADD COLUMN error_message TEXT")
    if not column_exists(conn, "derived_artifacts", "width"):
        conn.execute("ALTER TABLE derived_artifacts ADD COLUMN width INTEGER")
    if not column_exists(conn, "derived_artifacts", "height"):
        conn.execute("ALTER TABLE derived_artifacts ADD COLUMN height INTEGER")
    if not column_exists(conn, "derived_artifacts", "updated_at"):
        conn.execute("ALTER TABLE derived_artifacts ADD COLUMN updated_at TEXT")
        conn.execute("UPDATE derived_artifacts SET updated_at=created_at WHERE updated_at IS NULL")
    _migrate_derived_artifacts_unique_constraint(conn)
    if table_exists(conn, "scan_jobs"):
        _create_job_lifecycle_events(conn)
    conn.execute("UPDATE derived_artifacts SET encrypted=0 WHERE encrypted<>0")


def _create_job_lifecycle_events(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS job_lifecycle_events (
          event_id TEXT PRIMARY KEY,
          job_kind TEXT NOT NULL,
          job_id TEXT NOT NULL,
          action TEXT NOT NULL,
          previous_status TEXT,
          next_status TEXT,
          safe_boundary TEXT,
          diagnostic_json TEXT,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


def _migrate_derived_artifacts_unique_constraint(conn) -> None:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='derived_artifacts'"
    ).fetchone()
    create_sql = (row or {}).get("sql") or ""
    if "UNIQUE(asset_id, artifact_type)" not in create_sql:
        return
    conn.execute("ALTER TABLE derived_artifacts RENAME TO derived_artifacts_old")
    conn.execute(
        """
        CREATE TABLE derived_artifacts (
          artifact_id TEXT PRIMARY KEY,
          asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
          segment_id TEXT REFERENCES segments(segment_id) ON DELETE CASCADE,
          artifact_type TEXT NOT NULL,
          relative_path TEXT NOT NULL,
          artifact_path TEXT,
          legacy_path TEXT,
          generation_method TEXT,
          error_message TEXT,
          encrypted INTEGER NOT NULL DEFAULT 0,
          size_bytes INTEGER NOT NULL,
          width INTEGER,
          height INTEGER,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          UNIQUE(artifact_id)
        )
        """
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO derived_artifacts(
          artifact_id, asset_id, segment_id, artifact_type, relative_path, artifact_path,
          legacy_path, generation_method, error_message, encrypted, size_bytes, width, height, created_at, updated_at
        )
        SELECT artifact_id, asset_id, segment_id, artifact_type, relative_path, artifact_path,
               legacy_path, generation_method, error_message, encrypted, size_bytes, width, height, created_at, updated_at
        FROM derived_artifacts_old
        """
    )
    conn.execute("DROP TABLE derived_artifacts_old")


__all__ = ["migrate_legacy_schema"]
