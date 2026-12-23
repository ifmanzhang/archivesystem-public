from __future__ import annotations

JOB_RUNTIME_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  job_id TEXT PRIMARY KEY,
  job_kind TEXT NOT NULL,
  status TEXT NOT NULL,
  phase TEXT NOT NULL DEFAULT 'queued',
  root_id TEXT REFERENCES library_roots(root_id) ON DELETE SET NULL,
  asset_id TEXT REFERENCES assets(asset_id) ON DELETE SET NULL,
  folder_path TEXT,
  scope_json TEXT,
  options_json TEXT,
  total_items INTEGER NOT NULL DEFAULT 0,
  processed_items INTEGER NOT NULL DEFAULT 0,
  success_items INTEGER NOT NULL DEFAULT 0,
  failed_items INTEGER NOT NULL DEFAULT 0,
  skipped_items INTEGER NOT NULL DEFAULT 0,
  progress_json TEXT,
  retry_of_job_id TEXT REFERENCES jobs(job_id) ON DELETE SET NULL,
  attempt_index INTEGER NOT NULL DEFAULT 1,
  retry_policy_json TEXT,
  error_code TEXT,
  error_message TEXT,
  failure_category TEXT,
  severity TEXT,
  retryable INTEGER NOT NULL DEFAULT 0,
  requires_user_action INTEGER NOT NULL DEFAULT 0,
  report_path TEXT,
  result_path TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  queued_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  started_at TEXT,
  paused_at TEXT,
  finished_at TEXT,
  last_heartbeat_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS job_items (
  item_id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
  stage TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  asset_id TEXT REFERENCES assets(asset_id) ON DELETE SET NULL,
  relative_path TEXT,
  source_json TEXT,
  attempt_index INTEGER NOT NULL DEFAULT 1,
  total_units INTEGER NOT NULL DEFAULT 0,
  processed_units INTEGER NOT NULL DEFAULT 0,
  bytes_total INTEGER NOT NULL DEFAULT 0,
  bytes_processed INTEGER NOT NULL DEFAULT 0,
  error_code TEXT,
  error_message TEXT,
  failure_category TEXT,
  severity TEXT,
  retryable INTEGER NOT NULL DEFAULT 0,
  requires_user_action INTEGER NOT NULL DEFAULT 0,
  diagnostic_json TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  started_at TEXT,
  finished_at TEXT
);

CREATE TRIGGER IF NOT EXISTS trg_job_items_require_identity_insert
BEFORE INSERT ON job_items
WHEN NEW.asset_id IS NULL AND COALESCE(NEW.relative_path, '')=''
BEGIN
  SELECT RAISE(ABORT, 'job item requires asset_id or relative_path');
END;

CREATE TRIGGER IF NOT EXISTS trg_job_items_require_identity_update
BEFORE UPDATE OF asset_id, relative_path ON job_items
WHEN NEW.asset_id IS NULL
  AND COALESCE(NEW.relative_path, '')=''
  AND NOT (OLD.asset_id IS NOT NULL AND NEW.asset_id IS NULL)
BEGIN
  SELECT RAISE(ABORT, 'job item requires asset_id or relative_path');
END;

CREATE TRIGGER IF NOT EXISTS trg_job_items_preserve_detached_asset_identity
AFTER UPDATE OF asset_id ON job_items
WHEN OLD.asset_id IS NOT NULL
  AND NEW.asset_id IS NULL
  AND COALESCE(NEW.relative_path, '')=''
BEGIN
  UPDATE job_items
  SET relative_path='__detached_asset__/' || OLD.asset_id || '/' || NEW.item_id
  WHERE item_id=NEW.item_id;
END;

CREATE TABLE IF NOT EXISTS job_events (
  event_id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
  item_id TEXT REFERENCES job_items(item_id) ON DELETE CASCADE,
  event_type TEXT NOT NULL,
  previous_status TEXT,
  next_status TEXT,
  actor TEXT NOT NULL DEFAULT 'system',
  safe_boundary TEXT,
  payload_json TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS job_retry_plans (
  retry_plan_id TEXT PRIMARY KEY,
  source_job_id TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
  status TEXT NOT NULL,
  mode TEXT NOT NULL,
  total_items INTEGER NOT NULL DEFAULT 0,
  retryable_items INTEGER NOT NULL DEFAULT 0,
  blocked_items INTEGER NOT NULL DEFAULT 0,
  ignored_items INTEGER NOT NULL DEFAULT 0,
  policy_json TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  executed_at TEXT
);
"""

__all__ = ["JOB_RUNTIME_SCHEMA"]
