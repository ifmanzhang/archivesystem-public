from __future__ import annotations

from typing import Iterable

from backend.app.domains.jobs.runtime._support import _json_dict, _load_json_dict, _unique_ids


class RetentionMixin:
    def compact_items_for_jobs(self, job_ids: Iterable[str]) -> int:
        compact_ids = _unique_ids(job_ids)
        if not compact_ids:
            return 0
        placeholders = ",".join("?" for _ in compact_ids)
        item_count = self.conn.execute(
            f"SELECT COUNT(*) AS count FROM job_items WHERE job_id IN ({placeholders})",
            compact_ids,
        ).fetchone()["count"]
        event_count = self.conn.execute(
            f"SELECT COUNT(*) AS count FROM job_events WHERE job_id IN ({placeholders})",
            compact_ids,
        ).fetchone()["count"]
        self.conn.execute(
            f"DELETE FROM job_items WHERE job_id IN ({placeholders})",
            compact_ids,
        )
        self.conn.execute(
            f"DELETE FROM job_events WHERE job_id IN ({placeholders})",
            compact_ids,
        )
        rows = self.conn.execute(
            f"SELECT job_id, progress_json FROM jobs WHERE job_id IN ({placeholders})",
            compact_ids,
        ).fetchall()
        for row in rows:
            progress = _load_json_dict(row["progress_json"])
            progress["compacted_items"] = True
            self.conn.execute(
                "UPDATE jobs SET progress_json=? WHERE job_id=?",
                (_json_dict(progress), row["job_id"]),
            )
        return int(item_count or 0) + int(event_count or 0)

    def prune_pending_items_for_terminal_jobs(self, job_ids: Iterable[str]) -> int:
        keep_ids = _unique_ids(job_ids)
        if not keep_ids:
            return 0
        placeholders = ",".join("?" for _ in keep_ids)
        pending_count = self.conn.execute(
            f"""
            SELECT COUNT(*) AS count
            FROM job_items
            WHERE status='pending'
              AND job_id IN ({placeholders})
            """,
            keep_ids,
        ).fetchone()["count"]
        self.conn.execute(
            f"""
            DELETE FROM job_items
            WHERE status='pending'
              AND job_id IN ({placeholders})
            """,
            keep_ids,
        )
        return int(pending_count or 0)


__all__ = ["RetentionMixin"]
