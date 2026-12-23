from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.domains.storage.job_history_retention import JobHistoryRetentionPolicy
from backend.app.domains.storage.storage_maintenance import compact_job_history
from backend.app.infrastructure.sqlite.database import connect_database, init_schema


class JobHistoryRetentionTest(unittest.TestCase):
    def test_compaction_covers_every_job_kind_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            conn = connect_database(Path(tmp) / "archive.db")
            try:
                init_schema(conn)
                _insert_root(conn)
                now = datetime.now()
                old_jobs: set[str] = set()
                recent_jobs: set[str] = set()
                for job_kind in ("scan", "copy_verify", "diagnostics_action"):
                    old_job = _insert_job(conn, f"old-{job_kind}", job_kind, "completed", now - timedelta(days=200))
                    recent_job = _insert_job(conn, f"recent-{job_kind}", job_kind, "completed", now - timedelta(days=1))
                    old_jobs.add(old_job)
                    recent_jobs.add(recent_job)
                    _insert_details(conn, old_job, status="succeeded")
                    _insert_details(conn, recent_job, status="succeeded")
                active_job = _insert_job(conn, "active-scan", "scan", "running", now - timedelta(days=200))
                _insert_details(conn, active_job, status="running")
                conn.commit()

                policy = JobHistoryRetentionPolicy(
                    keep_recent_terminal_jobs=1,
                    keep_recent_failed_cancelled_jobs=0,
                    completed_compact_after_days=90,
                )
                result = compact_job_history(conn, policy=policy)
                repeated = compact_job_history(conn, policy=policy)
                item_jobs = {row["job_id"] for row in conn.execute("SELECT DISTINCT job_id FROM job_items").fetchall()}
                event_jobs = {row["job_id"] for row in conn.execute("SELECT DISTINCT job_id FROM job_events").fetchall()}
                persisted_jobs = {row["job_id"] for row in conn.execute("SELECT job_id FROM jobs").fetchall()}
            finally:
                conn.close()

        self.assertEqual(
            {"kept_recent_jobs", "compacted_jobs", "deleted_old_items", "deleted_terminal_pending_items"},
            set(result),
        )
        self.assertEqual(3, result["kept_recent_jobs"])
        self.assertEqual(3, result["compacted_jobs"])
        self.assertEqual(9, result["deleted_old_items"])
        self.assertTrue(old_jobs.isdisjoint(item_jobs))
        self.assertTrue(old_jobs.isdisjoint(event_jobs))
        self.assertTrue(recent_jobs.issubset(item_jobs))
        self.assertTrue(recent_jobs.issubset(event_jobs))
        self.assertIn(active_job, item_jobs)
        self.assertIn(active_job, event_jobs)
        self.assertEqual(old_jobs | recent_jobs | {active_job}, persisted_jobs)
        self.assertEqual(0, repeated["compacted_jobs"])
        self.assertEqual(0, repeated["deleted_old_items"])
        self.assertEqual(0, repeated["deleted_terminal_pending_items"])

    def test_failure_window_applies_to_failed_cancelled_expired_and_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            conn = connect_database(Path(tmp) / "archive.db")
            try:
                init_schema(conn)
                _insert_root(conn)
                now = datetime.now()
                retained: set[str] = set()
                compacted: set[str] = set()
                for status in ("failed", "cancelled", "expired", "blocked"):
                    recent = _insert_job(conn, f"recent-{status}", "scan", status, now - timedelta(days=10))
                    old = _insert_job(conn, f"old-{status}", "scan", status, now - timedelta(days=400))
                    retained.add(recent)
                    compacted.add(old)
                    _insert_details(conn, recent, status="failed")
                    _insert_details(conn, old, status="failed")
                old_completed = _insert_job(conn, "old-completed", "scan", "completed", now - timedelta(days=400))
                compacted.add(old_completed)
                _insert_details(conn, old_completed, status="succeeded")
                conn.commit()

                result = compact_job_history(
                    conn,
                    policy=JobHistoryRetentionPolicy(
                        keep_recent_terminal_jobs=0,
                        keep_recent_failed_cancelled_jobs=0,
                        failed_cancelled_keep_days=180,
                        completed_compact_after_days=90,
                    ),
                )
                remaining = {row["job_id"] for row in conn.execute("SELECT DISTINCT job_id FROM job_items").fetchall()}
            finally:
                conn.close()

        self.assertEqual(5, result["compacted_jobs"])
        self.assertTrue(retained.issubset(remaining))
        self.assertTrue(compacted.isdisjoint(remaining))

    def test_recent_quota_is_shared_by_non_copy_kinds_and_separate_for_copy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            conn = connect_database(Path(tmp) / "archive.db")
            try:
                init_schema(conn)
                _insert_root(conn)
                now = datetime.now()
                for index, kind in enumerate(("scan", "metadata", "diagnostics_action", "copy_verify")):
                    job_id = _insert_job(
                        conn,
                        f"old-{kind}",
                        kind,
                        "completed",
                        now - timedelta(days=200 + index),
                    )
                    _insert_details(conn, job_id, status="succeeded")
                conn.commit()

                result = compact_job_history(
                    conn,
                    policy=JobHistoryRetentionPolicy(
                        keep_recent_terminal_jobs=1,
                        keep_recent_failed_cancelled_jobs=0,
                        completed_compact_after_days=90,
                    ),
                )
                remaining = {row["job_id"] for row in conn.execute("SELECT DISTINCT job_id FROM job_items").fetchall()}
            finally:
                conn.close()

        self.assertEqual(2, result["kept_recent_jobs"])
        self.assertEqual(2, result["compacted_jobs"])
        self.assertEqual({"old-scan", "old-copy_verify"}, remaining)

    def test_item_and_event_compaction_rolls_back_as_one_unit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            conn = connect_database(Path(tmp) / "archive.db")
            try:
                init_schema(conn)
                _insert_root(conn)
                now = datetime.now()
                old_job = _insert_job(conn, "old-scan", "scan", "completed", now - timedelta(days=400))
                _insert_job(conn, "recent-scan", "scan", "completed", now - timedelta(days=1))
                _insert_details(conn, old_job, status="succeeded")
                conn.commit()
                original = JobRuntimeService.compact_items_for_jobs

                def compact_then_fail(runtime: JobRuntimeService, job_ids) -> int:
                    original(runtime, job_ids)
                    raise RuntimeError("compaction interrupted")

                with patch.object(JobRuntimeService, "compact_items_for_jobs", new=compact_then_fail):
                    with self.assertRaisesRegex(RuntimeError, "compaction interrupted"):
                        compact_job_history(
                            conn,
                            policy=JobHistoryRetentionPolicy(
                                keep_recent_terminal_jobs=1,
                                keep_recent_failed_cancelled_jobs=0,
                                completed_compact_after_days=90,
                            ),
                        )

                self.assertFalse(conn.in_transaction)
                self.assertEqual(1, conn.execute("SELECT COUNT(*) AS count FROM job_items WHERE job_id=?", (old_job,)).fetchone()["count"])
                self.assertEqual(2, conn.execute("SELECT COUNT(*) AS count FROM job_events WHERE job_id=?", (old_job,)).fetchone()["count"])
                progress = conn.execute("SELECT progress_json FROM jobs WHERE job_id=?", (old_job,)).fetchone()["progress_json"]
            finally:
                conn.close()

        self.assertIsNone(progress)


def _stamp(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S")


def _insert_root(conn) -> None:
    conn.execute(
        """
        INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path)
        VALUES ('root-1', 'Root', 'C:/Root', 'C:/Root/.archive')
        """
    )


def _insert_job(conn, job_id: str, job_kind: str, status: str, when: datetime) -> str:
    terminal = status not in {"queued", "running", "pausing", "paused", "cancelling"}
    conn.execute(
        """
        INSERT INTO jobs(
          job_id, job_kind, status, phase, root_id, created_at, queued_at,
          started_at, finished_at, last_heartbeat_at
        )
        VALUES (?, ?, ?, ?, 'root-1', ?, ?, ?, ?, ?)
        """,
        (
            job_id,
            job_kind,
            status,
            status,
            _stamp(when),
            _stamp(when),
            _stamp(when),
            _stamp(when) if terminal else None,
            _stamp(when),
        ),
    )
    return job_id


def _insert_details(conn, job_id: str, *, status: str) -> None:
    item_id = f"item-{job_id}"
    conn.execute(
        "INSERT INTO job_items(item_id, job_id, stage, status, relative_path) VALUES (?, ?, 'work', ?, ?)",
        (item_id, job_id, status, f"{job_id}.jpg"),
    )
    conn.execute(
        "INSERT INTO job_events(event_id, job_id, item_id, event_type) VALUES (?, ?, ?, 'item_finished')",
        (f"item-event-{job_id}", job_id, item_id),
    )
    conn.execute(
        "INSERT INTO job_events(event_id, job_id, event_type) VALUES (?, ?, 'job_finished')",
        (f"job-event-{job_id}", job_id),
    )


if __name__ == "__main__":
    unittest.main()
