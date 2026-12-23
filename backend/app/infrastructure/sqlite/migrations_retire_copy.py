from __future__ import annotations

from .migration_utils import table_exists


def drop_legacy_copy_tables(conn) -> None:
    conn.execute("DROP TABLE IF EXISTS copy_job_items")
    conn.execute("DROP TABLE IF EXISTS copy_jobs")


def drop_legacy_copy_lifecycle_events(conn) -> dict[str, int]:
    """Retire copy events stranded by the original copy-table migration."""
    if not table_exists(conn, "job_lifecycle_events"):
        return {"retired_copy_lifecycle_events": 0}
    count = int(
        conn.execute(
            "SELECT COUNT(*) AS count FROM job_lifecycle_events WHERE job_kind='copy'"
        ).fetchone()["count"]
        or 0
    )
    conn.execute("DELETE FROM job_lifecycle_events WHERE job_kind='copy'")
    return {"retired_copy_lifecycle_events": count}


__all__ = ["drop_legacy_copy_lifecycle_events", "drop_legacy_copy_tables"]
