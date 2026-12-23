from __future__ import annotations


def create_job_runtime_indexes(conn) -> None:
    conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_kind_status_created ON jobs(job_kind, status, created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_root_status_created ON jobs(root_id, status, created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status_finished ON jobs(status, finished_at, created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_job_items_job_status ON job_items(job_id, status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_job_items_stage_status ON job_items(stage, status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_job_items_asset_stage ON job_items(asset_id, stage)")
    conn.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uidx_job_items_identity_asset
        ON job_items(job_id, stage, asset_id)
        WHERE asset_id IS NOT NULL
        """
    )
    conn.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uidx_job_items_identity_path
        ON job_items(job_id, stage, relative_path)
        WHERE relative_path IS NOT NULL
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_job_events_job_created ON job_events(job_id, created_at)")
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_job_events_semantic
        ON job_events(job_id, event_type, previous_status, next_status, safe_boundary)
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_job_retry_plans_source_status ON job_retry_plans(source_job_id, status)")


__all__ = ["create_job_runtime_indexes"]
