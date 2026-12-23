from __future__ import annotations

STORAGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS derived_artifacts (
  artifact_id TEXT PRIMARY KEY,
  asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
  segment_id TEXT REFERENCES segments(segment_id) ON DELETE CASCADE,
  artifact_type TEXT NOT NULL,
  relative_path TEXT NOT NULL,
  artifact_path TEXT,
  legacy_path TEXT,
  generation_method TEXT,
  source_content_signature TEXT,
  cache_version TEXT,
  export_policy TEXT NOT NULL DEFAULT 'rebuildable',
  rebuildable INTEGER NOT NULL DEFAULT 1,
  error_message TEXT,
  encrypted INTEGER NOT NULL DEFAULT 0,
  size_bytes INTEGER NOT NULL,
  width INTEGER,
  height INTEGER,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(artifact_id)
);

CREATE TABLE IF NOT EXISTS cleanup_plans (
  plan_id TEXT PRIMARY KEY,
  plan_hash TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  root_id TEXT REFERENCES library_roots(root_id) ON DELETE SET NULL,
  folder_path TEXT,
  types_json TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  started_at TEXT,
  finished_at TEXT,
  error_message TEXT
);

CREATE TABLE IF NOT EXISTS coverage_snapshots (
  snapshot_id TEXT PRIMARY KEY,
  root_id TEXT,
  folder_path TEXT NOT NULL DEFAULT '',
  media_types TEXT NOT NULL DEFAULT '',
  model_id TEXT NOT NULL DEFAULT '',
  qdrant_collection TEXT NOT NULL DEFAULT '',
  total_count INTEGER NOT NULL DEFAULT 0,
  thumbnail_fast INTEGER NOT NULL DEFAULT 0,
  thumbnail_verified INTEGER,
  embedding_fast INTEGER NOT NULL DEFAULT 0,
  embedding_verified INTEGER,
  verified_at TEXT,
  stale_reason TEXT,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(root_id, folder_path, media_types, model_id, qdrant_collection)
);

CREATE TABLE IF NOT EXISTS cleanup_audit (
  audit_id TEXT PRIMARY KEY,
  plan_id TEXT REFERENCES cleanup_plans(plan_id) ON DELETE SET NULL,
  root_id TEXT,
  folder_path TEXT,
  types_json TEXT NOT NULL,
  counts_json TEXT NOT NULL,
  bytes_deleted INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL,
  error_message TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS import_preflight_plans (
  plan_id TEXT PRIMARY KEY,
  plan_hash TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  root_path TEXT NOT NULL,
  target_root_id TEXT REFERENCES library_roots(root_id) ON DELETE SET NULL,
  target_root_path TEXT,
  media_types_json TEXT NOT NULL,
  include_jpegs INTEGER NOT NULL DEFAULT 0,
  dedupe_strategy TEXT NOT NULL DEFAULT 'fast',
  directory_signature TEXT NOT NULL,
  totals_json TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  started_at TEXT,
  finished_at TEXT,
  error_message TEXT
);

CREATE TABLE IF NOT EXISTS import_preflight_items (
  item_id TEXT PRIMARY KEY,
  plan_id TEXT NOT NULL REFERENCES import_preflight_plans(plan_id) ON DELETE CASCADE,
  category TEXT NOT NULL,
  source_relative_path TEXT NOT NULL,
  target_relative_path TEXT NOT NULL,
  absolute_path TEXT NOT NULL,
  file_name TEXT NOT NULL,
  size_bytes INTEGER NOT NULL DEFAULT 0,
  mtime_ns INTEGER NOT NULL DEFAULT 0,
  media_type TEXT,
  file_format TEXT,
  content_signature TEXT,
  reason TEXT,
  match_asset_id TEXT,
  match_root_id TEXT,
  match_root_name TEXT,
  match_relative_path TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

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
);
"""

__all__ = ["STORAGE_SCHEMA"]
