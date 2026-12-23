from __future__ import annotations

from pathlib import Path
import shutil
import sqlite3
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.domains.jobs.plan_runtime import finish_plan_runtime_job
from backend.app.domains.jobs.job_service import recover_interrupted_jobs
from backend.app.domains.jobs.worker_control import job_safe_boundary_decision
from backend.app.domains.storage.archive_package_inventory import active_job_counts
from backend.app.maintenance.diagnostics_job_guard import ensure_no_active_jobs
from backend.app.infrastructure.sqlite.database import connect_database, init_schema


REPO_ROOT = Path(__file__).resolve().parents[1]
SANDBOX_TMP = Path(".test_tmp").resolve()


class JobRuntimeServiceTest(unittest.TestCase):
    def setUp(self) -> None:
        SANDBOX_TMP.mkdir(parents=True, exist_ok=True)
        self.tmp = SANDBOX_TMP / f"job-runtime-{uuid4().hex}"
        self.tmp.mkdir()
        self.conn = connect_database(self.tmp / "archive.db")
        init_schema(self.conn)
        self.conn.execute(
            "INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path) VALUES ('root-1', 'Root', ?, ?)",
            (str(self.tmp / "media"), str(self.tmp / "sidecar")),
        )
        self.conn.commit()
        self.runtime = JobRuntimeService(self.conn)

    def tearDown(self) -> None:
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_schema_creates_canonical_runtime_tables(self) -> None:
        tables = {
            row["name"]
            for row in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }

        self.assertIn("jobs", tables)
        self.assertIn("job_items", tables)
        self.assertIn("job_events", tables)
        self.assertIn("job_retry_plans", tables)

    def test_item_identity_is_enforced_and_survives_asset_deletion(self) -> None:
        self.conn.execute(
            """
            INSERT INTO assets(
              asset_id, root_id, relative_path, absolute_path_hash, size_bytes,
              mtime_ns, file_format, media_type, content_signature
            )
            VALUES ('asset-identity', 'root-1', 'folder/photo.raw', 'identity-hash', 1, 1, 'raw', 'image', 'sig')
            """
        )
        job = self.runtime.create_job(job_kind="thumbnail", root_id="root-1")
        item = self.runtime.add_items(job["job_id"], "thumbnail", [{"asset_id": "asset-identity"}])[0]
        self.assertEqual("folder/photo.raw", item["relative_path"])

        self.conn.execute("DELETE FROM assets WHERE asset_id='asset-identity'")
        detached = self.runtime.get_item(item["item_id"])
        self.assertIsNone(detached["asset_id"])
        self.assertEqual("folder/photo.raw", detached["relative_path"])

        self.conn.execute(
            """
            INSERT INTO assets(
              asset_id, root_id, relative_path, absolute_path_hash, size_bytes,
              mtime_ns, file_format, media_type, content_signature
            )
            VALUES ('asset-without-path', 'root-1', 'folder/legacy.raw', 'legacy-hash', 1, 1, 'raw', 'image', 'legacy-sig')
            """
        )
        self.conn.execute(
            "INSERT INTO job_items(item_id, job_id, stage, status, asset_id) VALUES ('legacy-asset-item', ?, 'thumbnail', 'pending', 'asset-without-path')",
            (job["job_id"],),
        )
        self.conn.execute("DELETE FROM assets WHERE asset_id='asset-without-path'")
        legacy_detached = self.runtime.get_item("legacy-asset-item")
        self.assertIsNone(legacy_detached["asset_id"])
        self.assertEqual(
            "__detached_asset__/asset-without-path/legacy-asset-item",
            legacy_detached["relative_path"],
        )

        with self.assertRaisesRegex(sqlite3.IntegrityError, "requires asset_id or relative_path"):
            self.conn.execute(
                "INSERT INTO job_items(item_id, job_id, stage, status) VALUES ('identityless', ?, 'thumbnail', 'pending')",
                (job["job_id"],),
            )

    def test_lifecycle_events_and_finished_item_settlement(self) -> None:
        job = self.runtime.create_job(job_kind="thumbnail", root_id="root-1", phase="planning")
        items = self.runtime.add_items(
            job["job_id"],
            "thumbnail",
            [
                {"relative_path": "a.jpg"},
                {"relative_path": "b.jpg"},
            ],
        )
        self.runtime.start_job(job["job_id"], phase="thumbnailing")
        self.runtime.update_item(items[0]["item_id"], status="running")

        finished = self.runtime.finish_job(job["job_id"], status="completed", phase="completed")

        self.assertEqual("completed", finished["status"])
        self.assertEqual(2, finished["total_items"])
        self.assertEqual(2, finished["success_items"])
        rows = self.runtime.list_items(job["job_id"])
        self.assertEqual({"succeeded"}, {row["status"] for row in rows})
        events = [row["event_type"] for row in self.conn.execute("SELECT event_type FROM job_events WHERE job_id=?", (job["job_id"],)).fetchall()]
        self.assertIn("created", events)
        self.assertIn("started", events)
        self.assertIn("completed", events)

    def test_failed_job_settles_running_items_with_error_message(self) -> None:
        job = self.runtime.create_job(job_kind="copy_verify", root_id="root-1")
        items = self.runtime.add_items(
            job["job_id"],
            "copy",
            [{"relative_path": "card/clip.mov", "status": "running"}],
        )

        failed = self.runtime.fail_job(job["job_id"], "copy worker crashed", error_code="internal_error")

        self.assertEqual("failed", failed["status"])
        item = self.runtime.get_item(items[0]["item_id"])
        self.assertEqual("failed", item["status"])
        self.assertEqual("internal_error", item["error_code"])
        self.assertEqual("internal_error", item["failure_category"])
        self.assertEqual(1, item["retryable"])
        self.assertEqual(0, item["requires_user_action"])
        self.assertEqual("copy worker crashed", item["error_message"])

        plan = self.runtime.retry_plan_preview(job["job_id"])
        self.assertEqual([items[0]["item_id"]], plan["retryable_item_ids"])

    def test_recovery_cancels_active_jobs_and_items(self) -> None:
        active = self.runtime.create_job(job_kind="scan", root_id="root-1")
        done = self.runtime.create_job(job_kind="scan", root_id="root-1")
        active_items = self.runtime.add_items(active["job_id"], "scan", [{"relative_path": "a.raw", "status": "running"}])
        done_items = self.runtime.add_items(done["job_id"], "scan", [{"relative_path": "b.raw", "status": "pending"}])
        self.runtime.start_job(done["job_id"], phase="scan")
        self.runtime.finish_job(done["job_id"], status="completed")

        recovered = self.runtime.recover_interrupted_jobs()

        self.assertEqual(1, recovered)
        self.assertEqual("cancelled", self.runtime.get_job(active["job_id"])["status"])
        recovered_item = self.runtime.get_item(active_items[0]["item_id"])
        self.assertEqual("cancelled", recovered_item["status"])
        self.assertEqual("worker_interrupted", recovered_item["error_code"])
        self.assertEqual(1, recovered_item["retryable"])
        self.assertEqual("succeeded", self.runtime.get_item(done_items[0]["item_id"])["status"])

    def test_startup_recovery_and_active_guards_include_runtime_jobs(self) -> None:
        active = self.runtime.create_job(job_kind="copy_verify")
        items = self.runtime.add_items(active["job_id"], "copy", [{"relative_path": "a.mov", "status": "running"}])

        counts = active_job_counts(self.conn)
        self.assertEqual(1, counts["copy_jobs"])
        with self.assertRaises(ValueError):
            ensure_no_active_jobs(self.conn)

        recover_interrupted_jobs(self.conn)

        self.assertEqual("cancelled", self.runtime.get_job(active["job_id"])["status"])
        recovered_item = self.runtime.get_item(items[0]["item_id"])
        self.assertEqual("cancelled", recovered_item["status"])
        self.assertEqual("worker_interrupted", recovered_item["failure_category"])
        self.assertEqual(1, recovered_item["retryable"])

    def test_startup_recovery_fails_interrupted_plan_rows(self) -> None:
        self.conn.execute(
            """
            INSERT INTO cleanup_plans(plan_id, plan_hash, status, types_json, payload_json, expires_at)
            VALUES ('cleanup-plan', 'hash', 'executing', '[]', '{}', '2099-01-01 00:00:00')
            """
        )
        self.conn.execute(
            """
            INSERT INTO cleanup_audit(audit_id, plan_id, types_json, counts_json, status)
            VALUES ('cleanup-audit', 'cleanup-plan', '[]', '{}', 'executing')
            """
        )
        self.conn.execute(
            """
            INSERT INTO archive_package_plans(
              plan_id, plan_hash, status, package_name, package_path, staging_path,
              totals_json, readiness_json, payload_json, expires_at
            )
            VALUES ('archive-plan', 'hash', 'executing', 'archive.7z', 'archive.7z', 'stage', '[]', '{}', '{}', '2099-01-01 00:00:00')
            """
        )
        self.conn.execute(
            """
            INSERT INTO import_preflight_plans(
              plan_id, plan_hash, status, root_path, media_types_json, directory_signature, totals_json, expires_at
            )
            VALUES ('preflight-plan', 'hash', 'executing', 'C:/Import', '[]', 'sig', '{}', '2099-01-01 00:00:00')
            """
        )
        runtime_job = self.runtime.create_job(job_id="cleanup-plan", job_kind="storage_cleanup", phase="executing")
        self.runtime.start_job(runtime_job["job_id"], phase="executing")
        self.conn.commit()

        recover_interrupted_jobs(self.conn)

        for table, key_column, key in [
            ("cleanup_plans", "plan_id", "cleanup-plan"),
            ("cleanup_audit", "audit_id", "cleanup-audit"),
            ("archive_package_plans", "plan_id", "archive-plan"),
            ("import_preflight_plans", "plan_id", "preflight-plan"),
        ]:
            row = self.conn.execute(f"SELECT status, error_message FROM {table} WHERE {key_column}=?", (key,)).fetchone()
            self.assertEqual("failed", row["status"], table)
            self.assertIn("Previous local service stopped", row["error_message"])
        self.assertEqual("cancelled", self.runtime.get_job("cleanup-plan")["status"])

    def test_stale_running_jobs_fail_but_paused_jobs_are_left_alone(self) -> None:
        stale = self.runtime.create_job(job_kind="embedding", root_id="root-1")
        paused = self.runtime.create_job(job_kind="embedding", root_id="root-1")
        stale_items = self.runtime.add_items(stale["job_id"], "embedding", [{"relative_path": "a.raw", "status": "running"}])
        self.runtime.start_job(stale["job_id"], phase="embedding")
        self.runtime.start_job(paused["job_id"], phase="embedding")
        self.runtime.request_pause(paused["job_id"])
        self.runtime.mark_paused(paused["job_id"])
        self.conn.execute("UPDATE jobs SET last_heartbeat_at=datetime('now', '-2 hours') WHERE job_id IN (?, ?)", (stale["job_id"], paused["job_id"]))

        failed = self.runtime.fail_stale_jobs(stale_minutes=30, job_kind="embedding")

        self.assertEqual(1, failed)
        self.assertEqual("failed", self.runtime.get_job(stale["job_id"])["status"])
        stale_item = self.runtime.get_item(stale_items[0]["item_id"])
        self.assertEqual("failed", stale_item["status"])
        self.assertEqual("stale_heartbeat", stale_item["error_code"])
        self.assertEqual(1, stale_item["retryable"])
        self.assertEqual("paused", self.runtime.get_job(paused["job_id"])["status"])

    def test_retry_plan_and_retry_job_use_only_retryable_items(self) -> None:
        job = self.runtime.create_job(job_kind="copy_verify", root_id="root-1")
        retryable, blocked = self.runtime.add_items(
            job["job_id"],
            "copy",
            [
                {"relative_path": "a.mov", "status": "failed", "retryable": True, "error_code": "read_error"},
                {"relative_path": "b.mov", "status": "failed", "retryable": False, "error_code": "checksum_mismatch"},
            ],
        )
        self.runtime.ignore_items([blocked["item_id"]])

        plan = self.runtime.plan_retry(job["job_id"])
        retry_job = self.runtime.start_retry(plan["retry_plan_id"])

        self.assertEqual(2, plan["total_items"])
        self.assertEqual(1, plan["retryable_items"])
        self.assertEqual(1, plan["ignored_items"])
        self.assertEqual(job["job_id"], retry_job["retry_of_job_id"])
        retry_items = self.runtime.list_items(retry_job["job_id"])
        self.assertEqual(1, len(retry_items))
        self.assertEqual(retryable["relative_path"], retry_items[0]["relative_path"])

    def test_retry_plan_cannot_be_executed_twice(self) -> None:
        job = self.runtime.create_job(job_kind="thumbnail", root_id="root-1")
        self.runtime.add_items(
            job["job_id"],
            "thumbnailing",
            [{"relative_path": "a.raw", "status": "failed", "retryable": True, "error_code": "read_error"}],
        )

        plan = self.runtime.plan_retry(job["job_id"])
        first_retry = self.runtime.start_retry(plan["retry_plan_id"])

        with self.assertRaisesRegex(ValueError, "retry plan is not executable"):
            self.runtime.start_retry(plan["retry_plan_id"])

        retry_jobs = [
            row
            for row in self.conn.execute("SELECT job_id FROM jobs WHERE retry_of_job_id=?", (job["job_id"],)).fetchall()
        ]
        self.assertEqual([first_retry["job_id"]], [row["job_id"] for row in retry_jobs])

    def test_ignore_and_resolve_emit_one_item_transition_each(self) -> None:
        job = self.runtime.create_job(job_kind="thumbnail", root_id="root-1")
        ignored, resolved = self.runtime.add_items(
            job["job_id"],
            "thumbnailing",
            [
                {"relative_path": "ignore.raw", "status": "failed"},
                {"relative_path": "resolve.raw", "status": "failed"},
            ],
        )

        self.runtime.ignore_items([ignored["item_id"]])
        self.runtime.resolve_items([resolved["item_id"]])

        rows = self.conn.execute(
            """
            SELECT item_id, event_type, COUNT(*) AS count
            FROM job_events
            WHERE item_id IN (?, ?) AND event_type IN ('item_ignored', 'item_resolved')
            GROUP BY item_id, event_type
            """,
            (ignored["item_id"], resolved["item_id"]),
        ).fetchall()
        self.assertEqual(
            {
                (ignored["item_id"], "item_ignored", 1),
                (resolved["item_id"], "item_resolved", 1),
            },
            {(row["item_id"], row["event_type"], row["count"]) for row in rows},
        )

    def test_retry_plan_preview_validates_mode_like_execution(self) -> None:
        job = self.runtime.create_job(job_kind="thumbnail", root_id="root-1")
        self.runtime.add_items(
            job["job_id"],
            "thumbnailing",
            [{"relative_path": "a.raw", "status": "failed", "retryable": True, "error_code": "read_error"}],
        )

        with self.assertRaisesRegex(ValueError, "unsupported retry mode"):
            self.runtime.retry_plan_preview(job["job_id"], mode="retry_everything")
        with self.assertRaisesRegex(ValueError, "retry_selected requires item_ids"):
            self.runtime.retry_plan_preview(job["job_id"], mode="retry_selected")

    def test_no_item_job_keeps_explicit_counts_when_finished(self) -> None:
        job = self.runtime.create_job(job_kind="image_cluster", root_id="root-1", total_items=12)
        self.runtime.start_job(job["job_id"], phase="clustering")
        self.runtime.heartbeat(
            job["job_id"],
            processed_items=7,
            success_items=6,
            failed_items=1,
            total_items=12,
        )

        finished = self.runtime.finish_job(job["job_id"], status="completed_with_errors", phase="completed")

        self.assertEqual(12, finished["total_items"])
        self.assertEqual(7, finished["processed_items"])
        self.assertEqual(6, finished["success_items"])
        self.assertEqual(1, finished["failed_items"])

    def test_create_job_rejects_conflicting_identity(self) -> None:
        job = self.runtime.create_job(job_id="stable-id", job_kind="scan", root_id="root-1")

        self.assertEqual(job["job_id"], self.runtime.create_job(job_id="stable-id", job_kind="scan")["job_id"])
        with self.assertRaisesRegex(ValueError, "job kind"):
            self.runtime.create_job(job_id="stable-id", job_kind="metadata")
        with self.assertRaisesRegex(ValueError, "different root"):
            self.runtime.create_job(job_id="stable-id", job_kind="scan", root_id="other-root")

    def test_finish_transition_is_strict_and_terminal_repeat_is_idempotent(self) -> None:
        queued = self.runtime.create_job(job_kind="scan", root_id="root-1")
        with self.assertRaisesRegex(ValueError, "cannot finish queued"):
            self.runtime.finish_job(queued["job_id"], status="completed")

        self.runtime.start_job(queued["job_id"], phase="scan")
        completed = self.runtime.finish_job(queued["job_id"], status="completed")
        repeated = self.runtime.finish_job(queued["job_id"], status="completed")
        self.assertEqual(completed, repeated)
        with self.assertRaisesRegex(ValueError, "cannot change terminal"):
            self.runtime.finish_job(queued["job_id"], status="failed")

    def test_finish_cas_yields_to_committed_cancel_without_settling_as_success(self) -> None:
        job = self.runtime.create_job(job_kind="thumbnail", root_id="root-1")
        items = self.runtime.add_items(
            job["job_id"],
            "thumbnailing",
            [
                {"relative_path": "running.raw", "status": "running"},
                {"relative_path": "pending.raw", "status": "pending"},
            ],
        )
        self.runtime.start_job(job["job_id"], phase="thumbnailing")
        self.conn.commit()
        control_conn = connect_database(self.tmp / "archive.db")
        runtime = JobRuntimeService(self.conn)
        original_get_job = runtime.get_job
        control_committed = False

        def read_then_cancel(job_id: str) -> dict:
            nonlocal control_committed
            row = original_get_job(job_id)
            if not control_committed:
                control_committed = True
                JobRuntimeService(control_conn).request_cancel(job_id, actor="race-test")
                control_conn.commit()
            return row

        try:
            with patch.object(runtime, "get_job", side_effect=read_then_cancel):
                finished = runtime.finish_job(job["job_id"], status="completed", actor="worker")
            self.conn.commit()
        finally:
            control_conn.close()

        self.assertEqual("cancelled", finished["status"])
        self.assertEqual(
            {"cancelled"},
            {self.runtime.get_item(item["item_id"])["status"] for item in items},
        )
        events = [
            row["event_type"]
            for row in self.conn.execute(
                "SELECT event_type FROM job_events WHERE job_id=? ORDER BY created_at, event_id",
                (job["job_id"],),
            ).fetchall()
        ]
        self.assertEqual(1, events.count("cancel_requested"))
        self.assertEqual(1, events.count("cancelled"))
        self.assertNotIn("completed", events)

    def test_start_cas_yields_to_committed_cancel_without_started_event(self) -> None:
        job = self.runtime.create_job(job_kind="scan", root_id="root-1")
        item = self.runtime.add_items(
            job["job_id"],
            "scan",
            [{"relative_path": "queued.raw", "status": "pending"}],
        )[0]
        self.conn.commit()
        control_conn = connect_database(self.tmp / "archive.db")
        runtime = JobRuntimeService(self.conn)
        original_get_job = runtime.get_job
        control_committed = False

        def read_then_cancel(job_id: str) -> dict:
            nonlocal control_committed
            row = original_get_job(job_id)
            if not control_committed:
                control_committed = True
                JobRuntimeService(control_conn).request_cancel(job_id, actor="race-test")
                control_conn.commit()
            return row

        try:
            with patch.object(runtime, "get_job", side_effect=read_then_cancel):
                started = runtime.start_job(job["job_id"], phase="scan", actor="worker")
            self.conn.commit()
        finally:
            control_conn.close()

        self.assertEqual("cancelled", started["status"])
        self.assertEqual("cancelled", self.runtime.get_item(item["item_id"])["status"])
        events = [
            row["event_type"]
            for row in self.conn.execute(
                "SELECT event_type FROM job_events WHERE job_id=?",
                (job["job_id"],),
            ).fetchall()
        ]
        self.assertEqual(1, events.count("cancel_requested"))
        self.assertEqual(1, events.count("cancelled"))
        self.assertNotIn("started", events)

    def test_start_observes_precommitted_pause_or_resume_without_false_failure(self) -> None:
        queued = self.runtime.create_job(job_kind="scan", root_id="root-1")
        paused = self.runtime.create_job(job_kind="metadata", root_id="root-1")
        self.runtime.start_job(paused["job_id"], phase="metadata")
        self.runtime.request_pause(paused["job_id"], actor="race-test")
        self.runtime.mark_paused(paused["job_id"], actor="worker")
        self.conn.commit()
        control_conn = connect_database(self.tmp / "archive.db")
        control_runtime = JobRuntimeService(control_conn)
        try:
            control_runtime.request_pause(queued["job_id"], actor="race-test")
            control_runtime.request_resume(paused["job_id"], actor="race-test")
            control_conn.commit()
        finally:
            control_conn.close()

        pause_won = self.runtime.start_job(queued["job_id"], phase="scan", actor="worker")
        resume_won = self.runtime.start_job(paused["job_id"], phase="metadata", actor="worker")

        self.assertEqual("pausing", pause_won["status"])
        self.assertEqual("running", resume_won["status"])
        events = self.conn.execute(
            """
            SELECT job_id, event_type, COUNT(*) AS count
            FROM job_events
            WHERE job_id IN (?, ?) AND event_type IN ('started', 'failed')
            GROUP BY job_id, event_type
            """,
            (queued["job_id"], paused["job_id"]),
        ).fetchall()
        self.assertEqual(
            {(paused["job_id"], "started", 1)},
            {(row["job_id"], row["event_type"], row["count"]) for row in events},
        )

    def test_mark_paused_cas_yields_to_resume_without_paused_event(self) -> None:
        job = self.runtime.create_job(job_kind="embedding", root_id="root-1")
        item = self.runtime.add_items(
            job["job_id"],
            "embedding",
            [{"relative_path": "active.raw", "status": "running"}],
        )[0]
        self.runtime.start_job(job["job_id"], phase="embedding")
        self.runtime.request_pause(job["job_id"], actor="race-test")
        self.conn.commit()
        control_conn = connect_database(self.tmp / "archive.db")
        runtime = JobRuntimeService(self.conn)
        original_get_job = runtime.get_job
        control_committed = False

        def read_then_resume(job_id: str) -> dict:
            nonlocal control_committed
            row = original_get_job(job_id)
            if not control_committed:
                control_committed = True
                JobRuntimeService(control_conn).request_resume(job_id, actor="race-test")
                control_conn.commit()
            return row

        try:
            with patch.object(runtime, "get_job", side_effect=read_then_resume):
                paused = runtime.mark_paused(job["job_id"], actor="worker")
            self.conn.commit()
        finally:
            control_conn.close()

        self.assertEqual("running", paused["status"])
        self.assertEqual("running", self.runtime.get_item(item["item_id"])["status"])
        events = [
            row["event_type"]
            for row in self.conn.execute(
                "SELECT event_type FROM job_events WHERE job_id=?",
                (job["job_id"],),
            ).fetchall()
        ]
        self.assertEqual(1, events.count("resume_requested"))
        self.assertNotIn("paused", events)

    def test_finish_cas_completes_after_pause_request_without_leaving_paused_work(self) -> None:
        job = self.runtime.create_job(job_kind="metadata", root_id="root-1")
        item = self.runtime.add_items(
            job["job_id"],
            "metadata",
            [{"relative_path": "finished.raw", "status": "running"}],
        )[0]
        self.runtime.start_job(job["job_id"], phase="metadata")
        self.conn.commit()
        control_conn = connect_database(self.tmp / "archive.db")
        runtime = JobRuntimeService(self.conn)
        original_get_job = runtime.get_job
        control_committed = False

        def read_then_pause(job_id: str) -> dict:
            nonlocal control_committed
            row = original_get_job(job_id)
            if not control_committed:
                control_committed = True
                JobRuntimeService(control_conn).request_pause(job_id, actor="race-test")
                control_conn.commit()
            return row

        try:
            with patch.object(runtime, "get_job", side_effect=read_then_pause):
                finished = runtime.finish_job(job["job_id"], status="completed", actor="worker")
            self.conn.commit()
        finally:
            control_conn.close()

        self.assertEqual("completed", finished["status"])
        self.assertEqual("succeeded", self.runtime.get_item(item["item_id"])["status"])
        events = [
            row["event_type"]
            for row in self.conn.execute(
                "SELECT event_type FROM job_events WHERE job_id=?",
                (job["job_id"],),
            ).fetchall()
        ]
        self.assertEqual(1, events.count("pause_requested"))
        self.assertEqual(1, events.count("completed"))
        self.assertNotIn("paused", events)

    def test_cancel_request_cas_retries_after_concurrent_pause(self) -> None:
        job = self.runtime.create_job(job_kind="thumbnail", root_id="root-1")
        self.runtime.start_job(job["job_id"], phase="thumbnailing")
        self.conn.commit()
        control_conn = connect_database(self.tmp / "archive.db")
        runtime = JobRuntimeService(self.conn)
        original_get_job = runtime.get_job
        control_committed = False

        def read_then_pause(job_id: str) -> dict:
            nonlocal control_committed
            row = original_get_job(job_id)
            if not control_committed:
                control_committed = True
                JobRuntimeService(control_conn).request_pause(job_id, actor="race-test")
                control_conn.commit()
            return row

        try:
            with patch.object(runtime, "get_job", side_effect=read_then_pause):
                cancelling = runtime.request_cancel(job["job_id"], actor="race-test")
            self.conn.commit()
        finally:
            control_conn.close()

        self.assertEqual("cancelling", cancelling["status"])
        events = [
            row["event_type"]
            for row in self.conn.execute(
                "SELECT event_type FROM job_events WHERE job_id=?",
                (job["job_id"],),
            ).fetchall()
        ]
        self.assertEqual(1, events.count("pause_requested"))
        self.assertEqual(1, events.count("cancel_requested"))

    def test_resume_request_cas_retries_after_worker_marks_paused(self) -> None:
        job = self.runtime.create_job(job_kind="embedding", root_id="root-1")
        self.runtime.start_job(job["job_id"], phase="embedding")
        self.runtime.request_pause(job["job_id"], actor="race-test")
        self.conn.commit()
        control_conn = connect_database(self.tmp / "archive.db")
        runtime = JobRuntimeService(self.conn)
        original_get_job = runtime.get_job
        control_committed = False

        def read_then_mark_paused(job_id: str) -> dict:
            nonlocal control_committed
            row = original_get_job(job_id)
            if not control_committed:
                control_committed = True
                JobRuntimeService(control_conn).mark_paused(job_id, actor="worker")
                control_conn.commit()
            return row

        try:
            with patch.object(runtime, "get_job", side_effect=read_then_mark_paused):
                resumed = runtime.request_resume(job["job_id"], actor="race-test")
            self.conn.commit()
        finally:
            control_conn.close()

        self.assertEqual("running", resumed["status"])
        events = [
            row["event_type"]
            for row in self.conn.execute(
                "SELECT event_type FROM job_events WHERE job_id=?",
                (job["job_id"],),
            ).fetchall()
        ]
        self.assertEqual(1, events.count("paused"))
        self.assertEqual(1, events.count("resume_requested"))

    def test_item_update_cas_cannot_overwrite_cancelled_settlement(self) -> None:
        job = self.runtime.create_job(job_kind="video", root_id="root-1")
        item = self.runtime.add_items(
            job["job_id"],
            "video_proxy",
            [{"relative_path": "active.mov", "status": "running"}],
        )[0]
        self.runtime.start_job(job["job_id"], phase="video_proxy")
        self.conn.commit()
        control_conn = connect_database(self.tmp / "archive.db")
        runtime = JobRuntimeService(self.conn)
        original_get_item = runtime.get_item
        control_committed = False

        def read_then_cancel(item_id: str) -> dict:
            nonlocal control_committed
            row = original_get_item(item_id)
            if not control_committed:
                control_committed = True
                JobRuntimeService(control_conn).finish_job(
                    job["job_id"],
                    status="cancelled",
                    actor="race-test",
                )
                control_conn.commit()
            return row

        try:
            with patch.object(runtime, "get_item", side_effect=read_then_cancel):
                updated = runtime.update_item(item["item_id"], status="succeeded", actor="worker")
            self.conn.commit()
        finally:
            control_conn.close()

        self.assertEqual("cancelled", updated["status"])
        events = [
            row["event_type"]
            for row in self.conn.execute(
                "SELECT event_type FROM job_events WHERE item_id=?",
                (item["item_id"],),
            ).fetchall()
        ]
        self.assertNotIn("item_succeeded", events)

    def test_item_writes_respect_parent_control_state_and_safe_boundary_semantics(self) -> None:
        cancelling_job = self.runtime.create_job(job_kind="video", root_id="root-1")
        cancelling_item = self.runtime.add_items(
            cancelling_job["job_id"],
            "video_proxy",
            [{"relative_path": "cancel.mov", "status": "running", "processed_units": 1}],
        )[0]
        self.runtime.start_job(cancelling_job["job_id"], phase="video_proxy")
        self.runtime.request_cancel(cancelling_job["job_id"], actor="race-test")

        late_status = self.runtime.update_item(cancelling_item["item_id"], status="succeeded", actor="worker")
        late_progress = self.runtime.update_item_progress(cancelling_item["item_id"], processed_units=99)

        self.assertEqual("running", late_status["status"])
        self.assertEqual(1, late_progress["processed_units"])

        pausing_job = self.runtime.create_job(job_kind="copy_verify", root_id="root-1")
        pausing_item = self.runtime.add_items(
            pausing_job["job_id"],
            "copy",
            [{"relative_path": "current.mov", "status": "running"}],
        )[0]
        self.runtime.start_job(pausing_job["job_id"], phase="copy")
        self.runtime.request_pause(pausing_job["job_id"], actor="race-test")

        completed_at_boundary = self.runtime.update_item(
            pausing_item["item_id"],
            status="succeeded",
            actor="worker",
        )

        self.assertEqual("succeeded", completed_at_boundary["status"])

    def test_safe_boundary_reloads_when_cancel_overtakes_pause_observation(self) -> None:
        job = self.runtime.create_job(job_kind="video", root_id="root-1")
        self.runtime.start_job(job["job_id"], phase="video_proxy")
        self.runtime.request_pause(job["job_id"], actor="race-test")
        self.conn.commit()
        control_conn = connect_database(self.tmp / "archive.db")
        original_mark_paused = JobRuntimeService.mark_paused
        control_committed = False

        def cancel_then_mark(runtime: JobRuntimeService, job_id: str, *, actor: str = "system") -> dict:
            nonlocal control_committed
            if not control_committed:
                control_committed = True
                JobRuntimeService(control_conn).request_cancel(job_id, actor="race-test")
                control_conn.commit()
            return original_mark_paused(runtime, job_id, actor=actor)

        try:
            with patch.object(JobRuntimeService, "mark_paused", new=cancel_then_mark):
                decision = job_safe_boundary_decision(
                    self.conn,
                    job["job_id"],
                    phase="video_proxy",
                    safe_boundary="race-test",
                )
        finally:
            control_conn.close()

        self.assertTrue(decision["should_stop"])
        self.assertEqual("cancelled", self.runtime.get_job(job["job_id"])["status"])

    def test_safe_boundary_stops_workers_for_non_cancel_terminal_jobs(self) -> None:
        job = self.runtime.create_job(job_kind="scan", root_id="root-1")
        self.runtime.start_job(job["job_id"], phase="scan")
        self.runtime.finish_job(job["job_id"], status="completed")

        decision = job_safe_boundary_decision(self.conn, job["job_id"], phase="scan")

        self.assertTrue(decision["should_stop"])
        self.assertEqual("safe_boundary_terminal", decision["action"])

    def test_repeated_cancel_boundary_is_settled_once(self) -> None:
        job = self.runtime.create_job(job_kind="metadata", root_id="root-1")
        self.runtime.start_job(job["job_id"], phase="metadata")
        self.runtime.request_cancel(job["job_id"], actor="race-test")

        first = job_safe_boundary_decision(self.conn, job["job_id"], safe_boundary="metadata:item")
        second = job_safe_boundary_decision(self.conn, job["job_id"], safe_boundary="metadata:final")

        self.assertTrue(first["should_stop"])
        self.assertTrue(second["should_stop"])
        self.assertEqual("cancelled", self.runtime.get_job(job["job_id"])["status"])
        events = self.conn.execute(
            """
            SELECT event_type, COUNT(*) AS count
            FROM job_events
            WHERE job_id=? AND event_type IN ('safe_boundary_cancel', 'cancelled')
            GROUP BY event_type
            """,
            (job["job_id"],),
        ).fetchall()
        self.assertEqual(
            {("safe_boundary_cancel", 1), ("cancelled", 1)},
            {(row["event_type"], row["count"]) for row in events},
        )

    def test_terminal_job_rejects_new_items_and_deduplicates_artifact_or_failure_updates(self) -> None:
        job = self.runtime.create_job(job_kind="scan", root_id="root-1")
        item = self.runtime.add_items(job["job_id"], "scan", [{"relative_path": "existing.raw"}])[0]
        self.runtime.start_job(job["job_id"], phase="scan")
        completed = self.runtime.finish_job(job["job_id"], status="completed")

        duplicate = self.runtime.add_items(job["job_id"], "scan", [{"relative_path": "existing.raw"}])
        with self.assertRaisesRegex(ValueError, "cannot add items"):
            self.runtime.add_items(job["job_id"], "scan", [{"relative_path": "late.raw"}])
        first_artifact = self.runtime.set_job_artifacts(job["job_id"], result_path="result.json")
        second_artifact = self.runtime.set_job_artifacts(job["job_id"], result_path="result.json")
        late_failure = self.runtime.fail_job(job["job_id"], "late callback failed", actor="worker")

        self.assertEqual([item["item_id"]], [row["item_id"] for row in duplicate])
        self.assertEqual("result.json", first_artifact["result_path"])
        self.assertEqual(first_artifact, second_artifact)
        self.assertEqual(completed["status"], late_failure["status"])
        events = [
            row["event_type"]
            for row in self.conn.execute(
                "SELECT event_type FROM job_events WHERE job_id=?",
                (job["job_id"],),
            ).fetchall()
        ]
        self.assertEqual(1, events.count("item_created"))
        self.assertEqual(1, events.count("artifacts_updated"))
        self.assertNotIn("failed", events)

    def test_plan_finish_cancel_winner_has_no_failure_items_or_artifacts(self) -> None:
        job = self.runtime.create_job(job_id="plan-cancel", job_kind="storage_cleanup", root_id="root-1")
        self.runtime.start_job(job["job_id"], phase="executing")
        self.runtime.request_cancel(job["job_id"], actor="race-test")

        finished = finish_plan_runtime_job(
            self.conn,
            job_id=job["job_id"],
            status="failed",
            phase="failed",
            error_message="late plan failure",
            failed_items=[{"kind": "cleanup", "id": "late", "error": "late plan failure"}],
            result_path="late-result.json",
            report_path="late-report.json",
        )

        self.assertIsNotNone(finished)
        self.assertEqual("cancelled", finished["status"])
        self.assertIsNone(finished["result_path"])
        self.assertIsNone(finished["report_path"])
        self.assertEqual([], self.runtime.list_items(job["job_id"]))
        event_types = {
            row["event_type"]
            for row in self.conn.execute(
                "SELECT event_type FROM job_events WHERE job_id=?",
                (job["job_id"],),
            ).fetchall()
        }
        self.assertNotIn("artifacts_updated", event_types)
        self.assertNotIn("failed", event_types)

    def test_heartbeat_updates_snapshot_without_growing_event_history(self) -> None:
        job = self.runtime.create_job(job_kind="copy_verify", root_id="root-1")
        self.runtime.start_job(job["job_id"], phase="copy")
        baseline = self.conn.execute(
            "SELECT COUNT(*) AS count FROM job_events WHERE job_id=?",
            (job["job_id"],),
        ).fetchone()["count"]

        for processed in range(50):
            self.runtime.heartbeat(job["job_id"], processed_items=processed, progress={"bytes": processed})

        count = self.conn.execute(
            "SELECT COUNT(*) AS count FROM job_events WHERE job_id=?",
            (job["job_id"],),
        ).fetchone()["count"]
        self.assertEqual(baseline, count)
        self.assertEqual(49, self.runtime.get_job(job["job_id"])["processed_items"])

    def test_late_heartbeat_cannot_change_cancelling_or_terminal_snapshot(self) -> None:
        job = self.runtime.create_job(job_kind="video", root_id="root-1")
        self.runtime.start_job(job["job_id"], phase="video_proxy")
        self.runtime.heartbeat(job["job_id"], processed_items=3, progress={"frame": 3})
        cancelling = self.runtime.request_cancel(job["job_id"], actor="race-test")

        late_cancelling = self.runtime.heartbeat(
            job["job_id"],
            phase="late_worker",
            processed_items=99,
            progress={"frame": 99},
        )

        self.assertEqual(cancelling, late_cancelling)
        cancelled = self.runtime.finish_job(job["job_id"], status="cancelled", phase="cancelled")
        late_terminal = self.runtime.heartbeat(
            job["job_id"],
            phase="late_worker",
            processed_items=100,
            progress={"frame": 100},
        )
        self.assertEqual(cancelled, late_terminal)

    def test_same_item_status_updates_progress_without_duplicate_transition_events(self) -> None:
        job = self.runtime.create_job(job_kind="video", root_id="root-1")
        item = self.runtime.add_items(
            job["job_id"],
            "video_proxy",
            [{"relative_path": "video.mov"}],
        )[0]

        self.runtime.update_item(item["item_id"], status="running", diagnostic={"frame": 1})
        updated = self.runtime.update_item(item["item_id"], status="running", diagnostic={"frame": 2})

        count = self.conn.execute(
            "SELECT COUNT(*) AS count FROM job_events WHERE item_id=? AND event_type='item_running'",
            (item["item_id"],),
        ).fetchone()["count"]
        self.assertEqual(1, count)
        self.assertIn('"frame": 2', updated["diagnostic_json"])

    def test_unfiltered_job_list_prioritizes_active_jobs_over_recent_history(self) -> None:
        active = self.runtime.create_job(job_kind="scan", root_id="root-1")
        self.runtime.start_job(active["job_id"], phase="scan")
        for _index in range(25):
            terminal = self.runtime.create_job(job_kind="thumbnail", root_id="root-1")
            self.runtime.start_job(terminal["job_id"], phase="thumbnail")
            self.runtime.finish_job(terminal["job_id"], status="completed", phase="completed")

        listed = self.runtime.list_jobs(limit=20)

        self.assertEqual(active["job_id"], listed[0]["job_id"])
        self.assertIn(active["job_id"], {job["job_id"] for job in listed})

    def test_job_list_supports_failure_workbench_limit(self) -> None:
        for _index in range(225):
            self.runtime.create_job(job_kind="thumbnail", root_id="root-1")

        listed = self.runtime.list_jobs(limit=500)

        self.assertEqual(225, len(listed))

    def test_logical_item_insert_is_idempotent_across_connections(self) -> None:
        job = self.runtime.create_job(job_kind="thumbnail", root_id="root-1")
        self.conn.commit()
        barrier = threading.Barrier(2)
        item_ids: list[str] = []
        errors: list[BaseException] = []

        def insert_from_connection() -> None:
            conn = connect_database(self.tmp / "archive.db")
            try:
                barrier.wait(timeout=5)
                items = JobRuntimeService(conn).add_items(
                    job["job_id"],
                    "thumbnailing",
                    [{"relative_path": "same/image.raw"}],
                )
                conn.commit()
                item_ids.append(items[0]["item_id"])
            except BaseException as exc:
                errors.append(exc)
            finally:
                conn.close()

        threads = [threading.Thread(target=insert_from_connection) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertEqual([], errors)
        self.assertEqual(2, len(item_ids))
        self.assertEqual(1, len(set(item_ids)))
        count = self.conn.execute(
            "SELECT COUNT(*) AS count FROM job_items WHERE job_id=? AND stage='thumbnailing'",
            (job["job_id"],),
        ).fetchone()["count"]
        self.assertEqual(1, count)


class JobRuntimeArchitectureGuardTest(unittest.TestCase):
    def test_canonical_status_writes_stay_inside_runtime_package(self) -> None:
        offenders: list[str] = []
        runtime_root = REPO_ROOT / "backend" / "app" / "domains" / "jobs" / "runtime"
        for path in (REPO_ROOT / "backend" / "app").rglob("*.py"):
            if runtime_root in path.parents:
                continue
            if path.name in {"migrations_job_single_track.py", "schema_job_runtime.py"} and path.parent == (
                REPO_ROOT / "backend" / "app" / "infrastructure" / "sqlite"
            ):
                continue
            text = path.read_text(encoding="utf-8")
            markers = (
                "INSERT INTO jobs",
                "UPDATE jobs\n",
                "UPDATE jobs SET",
                "INSERT INTO job_items",
                "UPDATE job_items\n",
                "UPDATE job_items SET",
            )
            if any(marker in text for marker in markers):
                offenders.append(str(path.relative_to(REPO_ROOT)))

        self.assertEqual([], offenders)


if __name__ == "__main__":
    unittest.main()
