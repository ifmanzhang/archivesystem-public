from __future__ import annotations

import sqlite3


RECOVERY_ERROR_MESSAGE = "Previous local service stopped before this task finished"


def recover_interrupted_plan_jobs(conn: sqlite3.Connection, *, error_message: str = RECOVERY_ERROR_MESSAGE) -> int:
    total = 0
    total += _fail_table(conn, "cleanup_plans", error_message=error_message)
    total += _fail_table(conn, "cleanup_audit", error_message=error_message)
    total += _fail_table(conn, "archive_package_plans", error_message=error_message)
    total += _fail_table(conn, "import_preflight_plans", error_message=error_message)
    return total


def _fail_table(conn: sqlite3.Connection, table: str, *, error_message: str) -> int:
    row = conn.execute(f"SELECT COUNT(*) AS count FROM {table} WHERE status='executing'").fetchone()
    if table == "cleanup_audit":
        conn.execute(
            """
            UPDATE cleanup_audit
            SET status='failed',
                error_message=COALESCE(error_message, ?)
            WHERE status='executing'
            """,
            (error_message,),
        )
    else:
        conn.execute(
            f"""
            UPDATE {table}
            SET status='failed',
                error_message=COALESCE(error_message, ?),
                finished_at=CURRENT_TIMESTAMP
            WHERE status='executing'
            """,
            (error_message,),
        )
    return int(row["count"] or 0)


__all__ = ["RECOVERY_ERROR_MESSAGE", "recover_interrupted_plan_jobs"]
