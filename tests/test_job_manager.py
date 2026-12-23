from __future__ import annotations

from pathlib import Path
import json
import shutil
import threading
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend.app.domains.jobs.job_manager import JobManager
from backend.app.domains.jobs.job_repository import JobRepository
from backend.app.domains.jobs.job_service import JobService, recover_interrupted_jobs
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.domains.jobs.worker_control import job_safe_boundary_decision
from backend.app.domains.scanner.scanner_jobs import wait_for_thumbnail_job_turn
from backend.app.infrastructure.sqlite.database import connect_database, init_schema


SANDBOX_TMP = Path(".test_tmp").resolve()


class JobManagerTest(unittest.TestCase):
    def setUp(self) -> None:
        SANDBOX_TMP.mkdir(parents=True, exist_ok=True)
        self.tmp = SANDBOX_TMP / f"job-manager-{uuid4().hex}"
        self.tmp.mkdir()
        self.conn = connect_database(self.tmp / "archive.db")
        init_schema(self.conn)
        self.conn.execute(
            "INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path) VALUES ('root-1', 'Root', ?, ?)",
            (str(self.tmp / "media"), str(self.tmp / "sidecar")),
        )
        self.conn.execute(
            """
            INSERT INTO assets(
              asset_id, root_id, relative_path, absolute_path_hash, size_bytes,
              mtime_ns, file_format, media_type, content_signature
            )
            VALUES ('asset-1', 'root-1', 'a.raw', 'hash-a', 1, 1, 'raw', 'image', 'sig-a')
            """
        )
        self.conn.commit()
        self.lock = threading.RLock()
        self.runtime = JobRuntimeService(self.conn)
        self.manager = JobManager(self.conn)
        self.service = JobService(lock=self.lock, require_conn=lambda: self.conn)

    def tearDown(self) -> None:
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_manager_items_and_heartbeat_update_only_canonical_runtime(self) -> None:
        job = self.runtime.create_job(job_kind="thumbnail", root_id="root-1")
        self.runtime.start_job(job["job_id"], phase="thumbnailing")

        self.manager.insert_items(
            job["job_id"],
            "thumbnailing",
            [
                {"asset_id": "asset-1", "relative_path": "a.raw"},
                {"asset_id": "asset-1", "relative_path": "duplicate-name.raw"},
            ],
        )
        self.manager.update_item(
            job_id=job["job_id"],
            stage="thumbnailing",
            asset_id="asset-1",
            status="running",
            processed_units=4,
            total_units=10,
        )
        self.manager.update_item(
            job_id=job["job_id"],
            stage="thumbnailing",
            asset_id="asset-1",
            status="done",
            processed_units=10,
        )
        self.manager.heartbeat(
            job["job_id"],
            scan_phase="thumbnailing",
            processed_files=1,
            total_files=1,
            success_files=1,
            progress={"message": "done"},
        )

        items = self.runtime.list_items(job["job_id"])
        self.assertEqual(1, len(items))
        self.assertEqual("succeeded", items[0]["status"])
        self.assertEqual(10, items[0]["total_units"])
        persisted = self.runtime.get_job(job["job_id"])
        self.assertEqual("thumbnailing", persisted["phase"])
        self.assertEqual(1, persisted["processed_items"])
        tables = {row["name"] for row in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertNotIn("scan_jobs", tables)
        self.assertNotIn("scan_job_items", tables)

    def test_pause_resume_cancel_are_consumed_at_canonical_safe_boundaries(self) -> None:
        job = self.runtime.create_job(job_kind="embedding", root_id="root-1")
        self.runtime.start_job(job["job_id"], phase="embedding")
        self.assertEqual("pausing", self.manager.pause(job["job_id"])["status"])

        with patch(
            "backend.app.domains.jobs.worker_control.time.sleep",
            side_effect=lambda _seconds: self.manager.resume(job["job_id"]),
        ):
            decision = job_safe_boundary_decision(
                self.conn,
                job["job_id"],
                phase="embedding",
                safe_boundary="test:pause",
            )

        self.assertFalse(decision["should_stop"])
        self.assertEqual("running", self.runtime.get_job(job["job_id"])["status"])
        self.assertEqual("cancelling", self.manager.cancel(job["job_id"])["status"])
        cancelled = job_safe_boundary_decision(
            self.conn,
            job["job_id"],
            phase="embedding",
            safe_boundary="test:cancel",
        )
        self.assertTrue(cancelled["should_stop"])
        self.runtime.finish_job(job["job_id"], status="cancelled", phase="cancelled")
        events = {
            row["event_type"]
            for row in self.conn.execute("SELECT event_type FROM job_events WHERE job_id=?", (job["job_id"],))
        }
        self.assertTrue(
            {"pause_requested", "paused", "resume_requested", "cancel_requested", "safe_boundary_cancel", "cancelled"}.issubset(events)
        )

    def test_create_or_reuse_is_scoped_by_kind_root_and_folder(self) -> None:
        first, created = self.service.create_or_reuse_processing_job(
            "root-1",
            job_type="thumbnail",
            target_folder_path="folder/a",
        )
        same, reused = self.service.create_or_reuse_processing_job(
            "root-1",
            job_type="thumbnail",
            target_folder_path="folder/a",
        )
        other_folder, _ = self.service.create_or_reuse_processing_job(
            "root-1",
            job_type="thumbnail",
            target_folder_path="folder/b",
        )
        other_kind, _ = self.service.create_or_reuse_processing_job(
            "root-1",
            job_type="metadata",
            target_folder_path="folder/a",
        )

        self.assertTrue(created)
        self.assertFalse(reused)
        self.assertEqual(first["job_id"], same["job_id"])
        self.assertNotEqual(first["job_id"], other_folder["job_id"])
        self.assertNotEqual(first["job_id"], other_kind["job_id"])

    def test_simultaneous_create_or_reuse_produces_one_active_job(self) -> None:
        barrier = threading.Barrier(2)
        results: list[tuple[str, bool]] = []
        errors: list[BaseException] = []

        def create() -> None:
            try:
                barrier.wait(timeout=5)
                job, created = self.service.create_or_reuse_processing_job(
                    "root-1",
                    job_type="thumbnail",
                    target_folder_path="same",
                )
                results.append((job["job_id"], created))
            except BaseException as exc:
                errors.append(exc)

        threads = [threading.Thread(target=create) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertEqual([], errors)
        self.assertEqual(1, len({job_id for job_id, _created in results}))
        self.assertEqual([False, True], sorted(created for _job_id, created in results))

    def test_thumbnail_queue_wait_consumes_pause_resume_and_cancel_without_global_lock(self) -> None:
        earlier = self.runtime.create_job(job_kind="thumbnail", root_id="root-1", phase="thumbnailing")
        waiting = self.runtime.create_job(job_kind="thumbnail", root_id="root-1", phase="planning")
        self.runtime.start_job(earlier["job_id"], phase="thumbnailing")
        self.conn.execute(
            "UPDATE jobs SET created_at=datetime('now', '-1 minute'), queued_at=datetime('now', '-1 minute') WHERE job_id=?",
            (earlier["job_id"],),
        )
        self.conn.commit()
        wait_results: list[bool] = []
        errors: list[BaseException] = []

        def wait_on_worker_connection() -> None:
            conn = connect_database(self.tmp / "archive.db")
            try:
                wait_results.append(
                    wait_for_thumbnail_job_turn(
                        conn,
                        job_id=waiting["job_id"],
                        root_id="root-1",
                        job_type="thumbnail",
                    )
                )
            except BaseException as exc:
                errors.append(exc)
            finally:
                conn.close()

        worker = threading.Thread(target=wait_on_worker_connection)
        worker.start()
        self._wait_until(
            lambda: (
                json.loads(self.runtime.get_job(waiting["job_id"])["progress_json"] or "{}").get("waiting_on_job_id")
                == earlier["job_id"]
            )
        )

        self.runtime.request_pause(waiting["job_id"])
        self.conn.commit()
        self._wait_until(lambda: self.runtime.get_job(waiting["job_id"])["status"] == "paused")
        self.runtime.request_resume(waiting["job_id"])
        self.conn.commit()
        self._wait_until(lambda: self.runtime.get_job(waiting["job_id"])["status"] == "running")
        self.runtime.request_cancel(waiting["job_id"])
        self.conn.commit()
        worker.join(timeout=10)

        self.assertFalse(worker.is_alive())
        self.assertEqual([], errors)
        self.assertEqual([True], wait_results)
        self.assertEqual("cancelled", self.runtime.get_job(waiting["job_id"])["status"])
        self.assertEqual("running", self.runtime.get_job(earlier["job_id"])["status"])

    def _wait_until(self, predicate, *, timeout: float = 5.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.05)
        self.fail("condition was not met before timeout")

    def test_stale_job_failure_settles_active_items(self) -> None:
        job = JobRepository(self.conn).create_scan_job(
            root_id="root-1",
            job_type="embedding",
            phase="embedding",
        )
        self.runtime.start_job(job["job_id"], phase="embedding")
        item = self.runtime.add_items(
            job["job_id"],
            "embedding",
            [{"asset_id": "asset-1", "status": "running"}],
        )[0]
        self.conn.execute(
            "UPDATE jobs SET last_heartbeat_at=datetime('now', '-2 hours') WHERE job_id=?",
            (job["job_id"],),
        )

        JobRepository(self.conn).fail_stale_active_jobs(job_type="embedding", stale_minutes=30)

        self.assertEqual("failed", self.runtime.get_job(job["job_id"])["status"])
        self.assertEqual("failed", self.runtime.get_item(item["item_id"])["status"])
        self.assertEqual("stale_heartbeat", self.runtime.get_item(item["item_id"])["error_code"])

    def test_startup_recovery_cancels_running_and_paused_jobs(self) -> None:
        running = self.runtime.create_job(job_kind="scan", root_id="root-1")
        paused = self.runtime.create_job(job_kind="metadata", root_id="root-1")
        running_item = self.runtime.add_items(running["job_id"], "scan", [{"relative_path": "a.raw", "status": "running"}])[0]
        self.runtime.start_job(running["job_id"], phase="scan")
        self.runtime.start_job(paused["job_id"], phase="metadata")
        self.runtime.request_pause(paused["job_id"])
        self.runtime.mark_paused(paused["job_id"])
        self.conn.commit()

        recover_interrupted_jobs(self.conn)

        self.assertEqual("cancelled", self.runtime.get_job(running["job_id"])["status"])
        self.assertEqual("cancelled", self.runtime.get_job(paused["job_id"])["status"])
        self.assertEqual("cancelled", self.runtime.get_item(running_item["item_id"])["status"])

    def test_service_list_jobs_keeps_legacy_response_shape_without_legacy_storage(self) -> None:
        job = self.service.create_processing_job("root-1", job_type="scan", phase="planning")

        rows = self.service.list_jobs()

        row = next(item for item in rows if item["job_id"] == job["job_id"])
        self.assertEqual("scan", row["job_type"])
        self.assertEqual("created", row["status"])
        self.assertEqual("planning", row["scan_phase"])

    def test_mark_failed_discards_partial_worker_writes(self) -> None:
        job = self.service.create_processing_job("root-1", job_type="scan", phase="scan")
        self.conn.commit()
        self.conn.execute("UPDATE assets SET scan_error='partial' WHERE asset_id='asset-1'")

        self.service.mark_failed(job["job_id"], "worker failed")

        asset = self.conn.execute("SELECT scan_error FROM assets WHERE asset_id='asset-1'").fetchone()
        self.assertIsNone(asset["scan_error"])
        self.assertEqual("failed", self.runtime.get_job(job["job_id"])["status"])

    def test_runtime_event_payload_is_canonical(self) -> None:
        job = self.runtime.create_job(job_kind="scan", root_id="root-1")

        event = self.runtime.record_event(
            job["job_id"],
            "worker_checkpoint",
            safe_boundary="scan:file",
            payload={"phase": "discovering"},
        )

        persisted = self.conn.execute("SELECT * FROM job_events WHERE event_id=?", (event["event_id"],)).fetchone()
        self.assertEqual("worker_checkpoint", persisted["event_type"])
        self.assertEqual("scan:file", persisted["safe_boundary"])
        self.assertIn("discovering", persisted["payload_json"])


if __name__ == "__main__":
    unittest.main()
