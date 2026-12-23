from __future__ import annotations

RELINK_SCHEMA = """
CREATE TABLE IF NOT EXISTS relink_candidates (
  candidate_id TEXT PRIMARY KEY,
  root_id TEXT NOT NULL REFERENCES library_roots(root_id) ON DELETE CASCADE,
  asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
  old_relative_path TEXT NOT NULL,
  new_relative_path TEXT NOT NULL,
  match_method TEXT NOT NULL,
  confidence TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  size_bytes INTEGER NOT NULL DEFAULT 0,
  mtime_ns INTEGER NOT NULL DEFAULT 0,
  hash_algorithm TEXT,
  hash_value TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  resolved_at TEXT,
  UNIQUE(asset_id, new_relative_path, match_method)
);
"""

__all__ = ["RELINK_SCHEMA"]
