from __future__ import annotations

CORE_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS library_roots (
  root_id TEXT PRIMARY KEY,
  display_name TEXT NOT NULL,
  root_path TEXT NOT NULL UNIQUE,
  sidecar_path TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'active',
  previous_root_path TEXT,
  last_seen_at TEXT,
  offline_since TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS schema_migrations (
  version INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  checksum TEXT,
  diagnostic_json TEXT,
  applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

__all__ = ["CORE_SCHEMA"]
