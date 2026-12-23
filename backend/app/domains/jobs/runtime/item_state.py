from __future__ import annotations

from typing import Any

from backend.app.core.errors import NotFoundError
from backend.app.domains.jobs.runtime._support import _unique_ids
from backend.app.domains.jobs.runtime.status import SETTLED_ITEM_STATUS_BY_JOB_STATUS


class ItemStateMixin:
    def settle_unfinished_items(
        self,
        job_id: str,
        *,
        job_status: str,
        error_message: str | None = None,
        error_code: str | None = None,
        failure_category: str | None = None,
        severity: str | None = None,
        retryable: bool | None = None,
        requires_user_action: bool | None = None,
    ) -> int:
        target_status = SETTLED_ITEM_STATUS_BY_JOB_STATUS.get(job_status)
        if not target_status:
            return 0
        retryable_value = None if retryable is None else (1 if retryable else 0)
        requires_user_action_value = None if requires_user_action is None else (1 if requires_user_action else 0)
        row = self.conn.execute(
            """
            UPDATE job_items
            SET status=?,
                error_code=COALESCE(error_code, ?),
                error_message=COALESCE(error_message, ?),
                failure_category=COALESCE(failure_category, ?),
                severity=COALESCE(severity, ?),
                retryable=CASE WHEN ? IS NULL THEN retryable ELSE ? END,
                requires_user_action=CASE WHEN ? IS NULL THEN requires_user_action ELSE ? END,
                finished_at=COALESCE(finished_at, CURRENT_TIMESTAMP)
            WHERE job_id=?
              AND status IN ('pending', 'running')
            """,
            (
                target_status,
                error_code,
                error_message,
                failure_category,
                severity,
                retryable_value,
                retryable_value,
                requires_user_action_value,
                requires_user_action_value,
                job_id,
            ),
        )
        return int(row.rowcount or 0)

    def ignore_items(self, item_ids: list[str], *, actor: str = "user") -> int:
        return self._mark_items(item_ids, status="ignored", actor=actor)

    def resolve_items(self, item_ids: list[str], *, actor: str = "user") -> int:
        return self._mark_items(item_ids, status="resolved", actor=actor)

    def _refresh_job_counts(self, job_id: str) -> None:
        row = self.conn.execute(
            """
            SELECT
              COUNT(*) AS total_items,
              SUM(CASE WHEN status NOT IN ('pending', 'running') THEN 1 ELSE 0 END) AS processed_items,
              SUM(CASE WHEN status IN ('succeeded', 'resolved') THEN 1 ELSE 0 END) AS success_items,
              SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed_items,
              SUM(CASE WHEN status IN ('skipped', 'ignored', 'cancelled') THEN 1 ELSE 0 END) AS skipped_items
            FROM job_items
            WHERE job_id=?
            """,
            (job_id,),
        ).fetchone()
        if not row or int(row["total_items"] or 0) == 0:
            return
        self.conn.execute(
            """
            UPDATE jobs
            SET total_items=?,
                processed_items=?,
                success_items=?,
                failed_items=?,
                skipped_items=?
            WHERE job_id=?
            """,
            (
                int(row["total_items"] or 0),
                int(row["processed_items"] or 0),
                int(row["success_items"] or 0),
                int(row["failed_items"] or 0),
                int(row["skipped_items"] or 0),
                job_id,
            ),
        )

    def _retry_candidate_items(self, job_id: str, *, item_ids: list[str] | None = None) -> list[dict[str, Any]]:
        params: list[Any] = [job_id]
        item_clause = ""
        if item_ids:
            item_clause = f"AND item_id IN ({','.join('?' for _ in item_ids)})"
            params.extend(item_ids)
        rows = self.conn.execute(
            f"""
            SELECT *
            FROM job_items
            WHERE job_id=?
              AND status IN ('failed', 'cancelled', 'ignored', 'resolved')
              {item_clause}
            ORDER BY created_at, item_id
            """,
            params,
        ).fetchall()
        return [dict(row) for row in rows]

    def _validate_item_ids_for_job(self, job_id: str, item_ids: list[str] | None) -> None:
        scoped_ids = _unique_ids(item_ids or [])
        if not scoped_ids:
            return
        placeholders = ",".join("?" for _ in scoped_ids)
        rows = self.conn.execute(
            f"""
            SELECT item_id
            FROM job_items
            WHERE job_id=?
              AND item_id IN ({placeholders})
            """,
            [job_id, *scoped_ids],
        ).fetchall()
        found = {row["item_id"] for row in rows}
        missing = [item_id for item_id in scoped_ids if item_id not in found]
        if missing:
            raise NotFoundError("job item not found for job")

    def _mark_items(self, item_ids: list[str], *, status: str, actor: str) -> int:
        count = 0
        for item_id in item_ids:
            if self.get_item(item_id)["status"] == status:
                continue
            self.update_item(item_id, status=status, actor=actor)
            count += 1
        return count


__all__ = ["ItemStateMixin"]
