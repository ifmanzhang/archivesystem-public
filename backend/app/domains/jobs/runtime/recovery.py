from __future__ import annotations

from typing import Any

from backend.app.infrastructure.sqlite.transactions import transaction


class RecoveryMixin:
    def recover_interrupted_jobs(self, *, error_message: str = "Previous local service stopped before this task finished") -> int:
        rows = self.conn.execute(
            """
            SELECT job_id
            FROM jobs
            WHERE status IN ('queued', 'running', 'pausing', 'paused', 'cancelling')
            """
        ).fetchall()
        count = 0
        for row in rows:
            self.finish_job(row["job_id"], status="cancelled", phase="cancelled", error_message=error_message, actor="recovery")
            count += 1
        return count

    def fail_stale_jobs(
        self,
        *,
        stale_minutes: int = 30,
        job_kind: str | None = None,
        error_message: str = "job stopped reporting progress",
    ) -> int:
        with transaction(self.conn, mode="IMMEDIATE"):
            params: list[Any] = [f"-{max(1, int(stale_minutes))} minutes"]
            kind_clause = ""
            if job_kind:
                kind_clause = "AND job_kind=?"
                params.append(job_kind)
            rows = self.conn.execute(
                f"""
                SELECT job_id
                FROM jobs
                WHERE status IN ('queued', 'running', 'pausing', 'cancelling')
                  AND datetime(last_heartbeat_at) < datetime('now', ?)
                  {kind_clause}
                """,
                params,
            ).fetchall()
            count = 0
            for row in rows:
                self.fail_job(row["job_id"], error_message, actor="stale-check", error_code="stale_heartbeat")
                count += 1
            return count


__all__ = ["RecoveryMixin"]
