from __future__ import annotations

ASSET_SCHEMA = """
CREATE TABLE IF NOT EXISTS assets (
  asset_id TEXT PRIMARY KEY,
  root_id TEXT NOT NULL REFERENCES library_roots(root_id) ON DELETE CASCADE,
  relative_path TEXT NOT NULL,
  absolute_path_hash TEXT NOT NULL,
  size_bytes INTEGER NOT NULL,
  mtime_ns INTEGER NOT NULL,
  file_format TEXT NOT NULL,
  media_type TEXT NOT NULL,
  camera_make TEXT,
  camera_model TEXT,
  lens_model TEXT,
  shot_at TEXT,
  shot_date TEXT,
  shot_year TEXT,
  shot_month TEXT,
  shot_day TEXT,
  scan_status TEXT NOT NULL DEFAULT 'indexed',
  scan_error TEXT,
  file_status TEXT NOT NULL DEFAULT 'online',
  previous_relative_path TEXT,
  missing_since TEXT,
  last_seen_at TEXT,
  content_signature TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(root_id, relative_path)
);

CREATE TABLE IF NOT EXISTS asset_folders (
  root_id TEXT NOT NULL REFERENCES library_roots(root_id) ON DELETE CASCADE,
  folder_path TEXT NOT NULL,
  name TEXT NOT NULL,
  parent_path TEXT,
  asset_count INTEGER NOT NULL DEFAULT 0,
  image_count INTEGER NOT NULL DEFAULT 0,
  video_count INTEGER NOT NULL DEFAULT 0,
  format_counts_json TEXT,
  camera_make_counts_json TEXT,
  camera_model_counts_json TEXT,
  lens_model_counts_json TEXT,
  shot_year_counts_json TEXT,
  shot_month_counts_json TEXT,
  shot_day_counts_json TEXT,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(root_id, folder_path)
);

CREATE TABLE IF NOT EXISTS folder_facets (
  root_id TEXT NOT NULL REFERENCES library_roots(root_id) ON DELETE CASCADE,
  folder_path TEXT NOT NULL,
  media_type TEXT NOT NULL,
  facet_type TEXT NOT NULL,
  facet_value TEXT NOT NULL,
  count INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(root_id, folder_path, media_type, facet_type, facet_value)
);

CREATE TABLE IF NOT EXISTS asset_folder_state (
  root_id TEXT PRIMARY KEY REFERENCES library_roots(root_id) ON DELETE CASCADE,
  asset_count INTEGER NOT NULL DEFAULT 0,
  max_asset_updated_at TEXT,
  rebuilt_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS asset_metadata (
  asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
  key TEXT NOT NULL,
  value TEXT NOT NULL,
  PRIMARY KEY(asset_id, key)
);

CREATE TABLE IF NOT EXISTS asset_adjustments (
  asset_id TEXT PRIMARY KEY REFERENCES assets(asset_id) ON DELETE CASCADE,
  adjustment_json TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 1,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS adjustment_presets (
  preset_id TEXT PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  adjustment_json TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 2,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS saved_views (
  saved_view_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('saved_search', 'smart_view')),
  query_json TEXT NOT NULL DEFAULT '{}',
  sort_by TEXT NOT NULL DEFAULT 'updated_at',
  sort_dir TEXT NOT NULL DEFAULT 'desc',
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS asset_tags (
  asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
  tag TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(asset_id, tag)
);

CREATE TABLE IF NOT EXISTS collections (
  collection_id TEXT PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS collection_items (
  collection_id TEXT NOT NULL REFERENCES collections(collection_id) ON DELETE CASCADE,
  asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(collection_id, asset_id)
);

CREATE TABLE IF NOT EXISTS image_cluster_runs (
  run_id TEXT PRIMARY KEY,
  job_id TEXT UNIQUE,
  root_id TEXT NOT NULL REFERENCES library_roots(root_id) ON DELETE CASCADE,
  scope_hash TEXT NOT NULL,
  scope_label TEXT NOT NULL,
  settings_hash TEXT NOT NULL,
  model_id TEXT NOT NULL,
  qdrant_collection TEXT NOT NULL,
  tightness TEXT NOT NULL,
  similarity_preset TEXT NOT NULL,
  similarity_weights_json TEXT NOT NULL DEFAULT '{}',
  algorithm_mode TEXT,
  status TEXT NOT NULL DEFAULT 'completed',
  generated_at TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  summary_json TEXT NOT NULL DEFAULT '{}',
  warnings_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS image_cluster_groups (
  group_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES image_cluster_runs(run_id) ON DELETE CASCADE,
  canonical_group_id TEXT NOT NULL,
  label TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'active',
  reviewed INTEGER NOT NULL DEFAULT 0,
  representative_asset_id TEXT REFERENCES assets(asset_id) ON DELETE SET NULL,
  size INTEGER NOT NULL,
  average_similarity REAL,
  max_similarity REAL,
  edge_count INTEGER NOT NULL DEFAULT 0,
  collection_id TEXT REFERENCES collections(collection_id) ON DELETE SET NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS image_cluster_members (
  run_id TEXT NOT NULL REFERENCES image_cluster_runs(run_id) ON DELETE CASCADE,
  group_id TEXT NOT NULL REFERENCES image_cluster_groups(group_id) ON DELETE CASCADE,
  asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
  role TEXT NOT NULL,
  rank INTEGER NOT NULL,
  similarity_to_representative REAL,
  content_signature_at_run TEXT,
  availability_status TEXT NOT NULL DEFAULT 'available',
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(run_id, group_id, asset_id)
);

CREATE TABLE IF NOT EXISTS image_cluster_edges (
  run_id TEXT NOT NULL REFERENCES image_cluster_runs(run_id) ON DELETE CASCADE,
  group_id TEXT NOT NULL REFERENCES image_cluster_groups(group_id) ON DELETE CASCADE,
  source_asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
  target_asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
  similarity REAL NOT NULL,
  rank INTEGER NOT NULL,
  explanation_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(run_id, group_id, source_asset_id, target_asset_id)
);

CREATE TABLE IF NOT EXISTS image_cluster_map_layouts (
  run_id TEXT PRIMARY KEY REFERENCES image_cluster_runs(run_id) ON DELETE CASCADE,
  method TEXT NOT NULL,
  random_seed INTEGER,
  coordinate_space TEXT NOT NULL DEFAULT 'unit_cube',
  point_count INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS image_cluster_map_nodes (
  run_id TEXT NOT NULL REFERENCES image_cluster_runs(run_id) ON DELETE CASCADE,
  asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
  group_id TEXT REFERENCES image_cluster_groups(group_id) ON DELETE SET NULL,
  role TEXT NOT NULL,
  x REAL NOT NULL,
  y REAL NOT NULL,
  z REAL NOT NULL,
  similarity_to_representative REAL,
  rank INTEGER NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(run_id, asset_id)
);

CREATE TABLE IF NOT EXISTS image_cluster_map_edges (
  run_id TEXT NOT NULL REFERENCES image_cluster_runs(run_id) ON DELETE CASCADE,
  group_id TEXT REFERENCES image_cluster_groups(group_id) ON DELETE SET NULL,
  source_asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
  target_asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
  similarity REAL NOT NULL,
  rank INTEGER NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(run_id, source_asset_id, target_asset_id)
);

CREATE TABLE IF NOT EXISTS image_cluster_decisions (
  decision_id TEXT PRIMARY KEY,
  root_id TEXT NOT NULL REFERENCES library_roots(root_id) ON DELETE CASCADE,
  run_id TEXT REFERENCES image_cluster_runs(run_id) ON DELETE SET NULL,
  target_type TEXT NOT NULL,
  target_key TEXT NOT NULL,
  decision TEXT NOT NULL,
  payload_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS image_cluster_action_batches (
  batch_id TEXT PRIMARY KEY,
  root_id TEXT NOT NULL REFERENCES library_roots(root_id) ON DELETE CASCADE,
  run_id TEXT REFERENCES image_cluster_runs(run_id) ON DELETE SET NULL,
  action TEXT NOT NULL,
  status TEXT NOT NULL,
  request_json TEXT NOT NULL,
  result_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

__all__ = ["ASSET_SCHEMA"]
