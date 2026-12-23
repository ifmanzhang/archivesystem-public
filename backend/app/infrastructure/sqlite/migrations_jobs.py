from __future__ import annotations

from .migration_utils import table_exists


def create_job_indexes(conn) -> None:
    """Create indexes only while a pre-canonical database is being upgraded."""
    if not table_exists(conn, "scan_jobs"):
        return
    conn.execute("CREATE INDEX IF NOT EXISTS idx_scan_jobs_root ON scan_jobs(root_id, created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_scan_jobs_type_status ON scan_jobs(job_type, status, created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_scan_jobs_status_finished ON scan_jobs(status, finished_at, created_at)")
    if table_exists(conn, "scan_job_items"):
        conn.execute("CREATE INDEX IF NOT EXISTS idx_scan_job_items_job_status ON scan_job_items(job_id, status)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_scan_job_items_asset_stage ON scan_job_items(asset_id, stage)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_scan_job_items_stage_status ON scan_job_items(stage, status)")
    if table_exists(conn, "job_lifecycle_events"):
        conn.execute("CREATE INDEX IF NOT EXISTS idx_job_lifecycle_events_job ON job_lifecycle_events(job_kind, job_id, created_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_job_lifecycle_events_action ON job_lifecycle_events(action, created_at)")


__all__ = ["create_job_indexes"]
