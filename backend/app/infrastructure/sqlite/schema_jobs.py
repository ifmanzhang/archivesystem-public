from __future__ import annotations

"""Legacy scan-job schema used only by migration and explicit rollback."""

LEGACY_JOB_SCHEMA = """
CREATE TABLE IF NOT EXISTS scan_jobs (
  job_id TEXT PRIMARY KEY,
  root_id TEXT NOT NULL REFERENCES library_roots(root_id) ON DELETE CASCADE,
  job_type TEXT NOT NULL DEFAULT 'scan',
  status TEXT NOT NULL,
  scan_phase TEXT NOT NULL DEFAULT 'processing',
  total_files INTEGER NOT NULL DEFAULT 0,
  processed_files INTEGER NOT NULL DEFAULT 0,
  created_assets INTEGER NOT NULL DEFAULT 0,
  updated_assets INTEGER NOT NULL DEFAULT 0,
  skipped_files INTEGER NOT NULL DEFAULT 0,
  failed_files INTEGER NOT NULL DEFAULT 0,
  progress_json TEXT,
  paused_at TEXT,
  last_heartbeat_at TEXT,
  error_message TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  started_at TEXT,
  finished_at TEXT
);

CREATE TABLE IF NOT EXISTS scan_job_items (
  item_id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL REFERENCES scan_jobs(job_id) ON DELETE CASCADE,
  asset_id TEXT REFERENCES assets(asset_id) ON DELETE CASCADE,
  relative_path TEXT,
  stage TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  total_units INTEGER NOT NULL DEFAULT 0,
  processed_units INTEGER NOT NULL DEFAULT 0,
  diagnostic_json TEXT,
  error_message TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  started_at TEXT,
  finished_at TEXT,
  UNIQUE(job_id, stage, asset_id, relative_path)
);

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
);
"""

__all__ = ["LEGACY_JOB_SCHEMA"]
