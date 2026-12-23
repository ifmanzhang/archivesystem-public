from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import time
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.domains.copy_verify.copy_verify import XxHash64
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.infrastructure.sqlite.database import connect_database
from backend.app.service import ArchiveService
from backend.app.infrastructure.vector_store import InMemoryVectorStore
from backend.app.routes.jobs import create_jobs_router
from tests.scanner_fixtures import make_archive_service, temporary_directory as managed_temporary_directory


@contextmanager
def temporary_directory():
    with managed_temporary_directory() as path:
        yield Path(path)


def make_settings(app_data: Path) -> Settings:
    return Settings(
        app_data=app_data,
        qdrant_url="memory://qdrant",
        qdrant_collection="image_embeddings_v1",
        embedding_dim=32,
        model_id="local_deterministic_image_v1",
        bind_host="127.0.0.1",
        bind_port=8000,
        frontend_dist=app_data.parent / "frontend" / "dist",
    )


def wait_for_terminal_job(service: ArchiveService, job_id: str, timeout: float = 15.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = service.get_copy_job(job_id)
        if job["status"] in {"completed", "completed_with_errors", "cancelled", "failed"}:
            return job
        time.sleep(0.05)
    raise AssertionError(f"copy job did not finish: {service.get_copy_job(job_id)}")


class CopyVerifyTest(unittest.TestCase):
    def test_xxhash64_known_vectors(self) -> None:
        empty = XxHash64()
        self.assertEqual("ef46db3751d8e999", empty.hexdigest())

        hello = XxHash64()
        hello.update(b"hello")
        self.assertEqual("26c7827d889f6da3", hello.hexdigest())

    def test_copy_job_creation_rolls_back_when_item_insert_fails(self) -> None:
        with temporary_directory() as base:
            source = base / "source"
            destination = base / "destination"
            source.mkdir()
            destination.mkdir()
            (source / "clip.mov").write_bytes(b"copy transaction")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            conn = service.require_conn()

            with patch.object(JobRuntimeService, "add_items", side_effect=RuntimeError("item insert failed")):
                with self.assertRaisesRegex(RuntimeError, "item insert failed"):
                    service.create_copy_job(source_path=str(source), destination_path=str(destination))

            self.assertEqual(0, conn.execute("SELECT COUNT(*) AS count FROM jobs").fetchone()["count"])
            self.assertFalse(conn.in_transaction)

    def test_copy_job_is_failed_when_its_worker_cannot_be_scheduled(self) -> None:
        with temporary_directory() as base:
            source = base / "source"
            destination = base / "destination"
            source.mkdir()
            destination.mkdir()
            (source / "clip.mov").write_bytes(b"copy scheduling")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            conn = service.require_conn()

            def reject_worker(_name: str, _func) -> None:
                raise RuntimeError("worker scheduler unavailable")

            service._run_background = reject_worker
            with self.assertRaisesRegex(RuntimeError, "worker scheduler unavailable"):
                service.create_copy_job(source_path=str(source), destination_path=str(destination))

            job = conn.execute("SELECT status, error_message FROM jobs WHERE job_kind='copy_verify' ORDER BY created_at DESC LIMIT 1").fetchone()
            self.assertEqual("failed", job["status"])
            self.assertIn("worker scheduler unavailable", job["error_message"])
            self.assertFalse(conn.in_transaction)

    def test_copy_worker_failure_discards_partial_sql_and_persists_failed_job(self) -> None:
        with temporary_directory() as base:
            source = base / "source"
            destination = base / "destination"
            library = base / "library"
            source.mkdir()
            destination.mkdir()
            library.mkdir()
            (source / "clip.mov").write_bytes(b"copy transaction")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(library))
            conn = service.require_conn()
            original_name = conn.execute(
                "SELECT display_name FROM library_roots WHERE root_id=?",
                (library_root["root_id"],),
            ).fetchone()["display_name"]
            copy_service = service.copy_job_service()
            copy_service._run_background = lambda _name, _callback: None
            job = copy_service.create_job(source_path=str(source), destination_path=str(destination))

            def fail_after_partial_sql(**_kwargs):
                conn.execute(
                    "UPDATE library_roots SET display_name='partial copy write' WHERE root_id=?",
                    (library_root["root_id"],),
                )
                raise RuntimeError("copy worker failed")

            with patch(
                "backend.app.domains.copy_verify.copy_job_service.copy_and_verify_file",
                side_effect=fail_after_partial_sql,
            ):
                copy_service.run_job(job["job_id"])

            self.assertFalse(conn.in_transaction)
            persisted = connect_database(service.settings.db_path)
            try:
                persisted_root = persisted.execute(
                    "SELECT display_name FROM library_roots WHERE root_id=?",
                    (library_root["root_id"],),
                ).fetchone()
                persisted_job = persisted.execute(
                    "SELECT status, error_message FROM jobs WHERE job_id=?",
                    (job["job_id"],),
                ).fetchone()
            finally:
                persisted.close()
            self.assertEqual(original_name, persisted_root["display_name"])
            self.assertEqual("failed", persisted_job["status"])
            self.assertIn("copy worker failed", persisted_job["error_message"])

    def test_copy_verify_streams_to_tmp_then_renames_and_preserves_source(self) -> None:
        with temporary_directory() as base:
            source = base / "source"
            destination = base / "destination"
            nested = source / "card1"
            nested.mkdir(parents=True)
            destination.mkdir()
            original = b"ArchiveSystem copy verify\n" * 1024
            source_file = nested / "clip.mov"
            source_file.write_bytes(original)
            before = source_file.stat()

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            job = service.create_copy_job(source_path=str(source), destination_path=str(destination))
            finished = wait_for_terminal_job(service, job["job_id"])

            self.assertEqual("completed", finished["status"])
            copied = destination / "card1" / "clip.mov"
            self.assertEqual(original, copied.read_bytes())
            after = source_file.stat()
            self.assertEqual(before.st_size, after.st_size)
            self.assertEqual(before.st_mtime_ns, after.st_mtime_ns)
            self.assertFalse((destination / "card1" / "clip.mov.archivesystem.tmp").exists())
            self.assertTrue((base / "app_data" / "reports" / "copy_verify" / f"copy_verify_{job['job_id']}.json").exists())
            item = finished["items"][0]
            self.assertEqual("verified", item["status"])
            self.assertEqual(item["source_hash"], item["destination_hash"])
            conn = service.require_conn()
            canonical = conn.execute("SELECT job_kind, status FROM jobs WHERE job_id=?", (job["job_id"],)).fetchone()
            self.assertEqual("copy_verify", canonical["job_kind"])
            self.assertEqual("completed", canonical["status"])
            legacy = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='copy_jobs'").fetchone()
            self.assertIsNone(legacy)

    def test_existing_destination_is_conflict_and_not_overwritten(self) -> None:
        with temporary_directory() as base:
            source = base / "source"
            destination = base / "destination"
            source.mkdir()
            destination.mkdir()
            (source / "same.arw").write_bytes(b"source")
            (destination / "same.arw").write_bytes(b"destination")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            job = service.create_copy_job(source_path=str(source), destination_path=str(destination))
            finished = wait_for_terminal_job(service, job["job_id"])

            self.assertEqual("completed_with_errors", finished["status"])
            self.assertEqual(b"destination", (destination / "same.arw").read_bytes())
            self.assertEqual("conflict", finished["items"][0]["status"])
            summary = service.job_service().runtime_failure_summary(job["job_id"])
            self.assertEqual(1, summary["requires_user_action_items"])
            self.assertEqual("destination_conflict", summary["buckets"][0]["bucket"])

    def test_copy_retry_rejects_conflict_only_failures_without_creating_empty_job(self) -> None:
        with temporary_directory() as base:
            source = base / "source"
            destination = base / "destination"
            source.mkdir()
            destination.mkdir()
            (source / "same.arw").write_bytes(b"source")
            (destination / "same.arw").write_bytes(b"destination")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            job = service.create_copy_job(source_path=str(source), destination_path=str(destination))
            finished = wait_for_terminal_job(service, job["job_id"])

            with self.assertRaisesRegex(ValueError, "no retryable failed items"):
                service.copy_job_service().retry_job(finished["job_id"])

            copy_jobs = service.list_copy_jobs()
            self.assertEqual([job["job_id"]], [item["job_id"] for item in copy_jobs])

    def test_link_files_are_skipped(self) -> None:
        with temporary_directory() as base:
            source = base / "source"
            destination = base / "destination"
            source.mkdir()
            destination.mkdir()
            (source / "shortcut.lnk").write_bytes(b"not followed")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            job = service.create_copy_job(source_path=str(source), destination_path=str(destination))
            finished = wait_for_terminal_job(service, job["job_id"])

            self.assertEqual("completed_with_errors", finished["status"])
            self.assertEqual("skipped_link", finished["items"][0]["status"])
            self.assertFalse((destination / "shortcut.lnk").exists())

    def test_multi_source_multi_destination_copy_creates_one_job_per_destination(self) -> None:
        with temporary_directory() as base:
            source_a = base / "card_a"
            source_b = base / "card_b"
            destination_a = base / "backup_a"
            destination_b = base / "backup_b"
            source_a.mkdir()
            source_b.mkdir()
            destination_a.mkdir()
            destination_b.mkdir()
            (source_a / "same.raw").write_bytes(b"source-a")
            (source_b / "same.raw").write_bytes(b"source-b")
            (source_b / "nested").mkdir()
            (source_b / "nested" / "clip.mov").write_bytes(b"video")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            jobs = service.create_copy_job(
                source_paths=[str(source_a), str(source_b)],
                destination_paths=[str(destination_a), str(destination_b)],
            )

            self.assertIsInstance(jobs, list)
            self.assertEqual(2, len(jobs))
            finished_jobs = [wait_for_terminal_job(service, job["job_id"]) for job in jobs]
            for finished in finished_jobs:
                self.assertEqual("completed", finished["status"])
                self.assertEqual(3, finished["total_files"])
                self.assertEqual(2, len(finished["source_roots"]))
                self.assertEqual(1, len(finished["destination_roots"]))
                item_paths = {item["relative_path"] for item in finished["items"]}
                self.assertEqual(
                    {
                        "card_a/same.raw",
                        "card_b/same.raw",
                        "card_b/nested/clip.mov",
                    },
                    item_paths,
                )
                self.assertTrue(all(item["source_root_path"] for item in finished["items"]))
                self.assertTrue(all(item["source_relative_path"] for item in finished["items"]))

            for destination in (destination_a, destination_b):
                self.assertEqual(b"source-a", (destination / "card_a" / "same.raw").read_bytes())
                self.assertEqual(b"source-b", (destination / "card_b" / "same.raw").read_bytes())
                self.assertEqual(b"video", (destination / "card_b" / "nested" / "clip.mov").read_bytes())

    def test_copy_retry_replays_retryable_failed_items(self) -> None:
        with temporary_directory() as base:
            source = base / "source"
            destination = base / "destination"
            source.mkdir()
            destination.mkdir()
            original = b"retry me"
            (source / "clip.mov").write_bytes(original)

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            job = service.create_copy_job(source_path=str(source), destination_path=str(destination))
            finished = wait_for_terminal_job(service, job["job_id"])
            self.assertEqual("completed", finished["status"])
            (destination / "clip.mov").unlink()

            conn = service.require_conn()
            runtime = JobRuntimeService(conn)
            item = runtime.list_items(job["job_id"])[0]
            conn.execute(
                """
                UPDATE job_items
                SET status='failed',
                    error_code='read_error',
                    error_message='transient read failure',
                    failure_category='read_error',
                    severity='error',
                    retryable=1,
                    requires_user_action=0
                WHERE item_id=?
                """,
                (item["item_id"],),
            )
            conn.commit()

            retry = service.copy_job_service().retry_job(job["job_id"])
            retry_finished = wait_for_terminal_job(service, retry["job_id"])

            self.assertEqual("completed", retry_finished["status"])
            self.assertEqual(job["job_id"], runtime.get_job(retry["job_id"])["retry_of_job_id"])
            self.assertEqual(original, (destination / "clip.mov").read_bytes())

    def test_unified_retry_endpoint_dispatches_copy_jobs(self) -> None:
        with temporary_directory() as base:
            source = base / "source"
            destination = base / "destination"
            source.mkdir()
            destination.mkdir()
            original = b"retry through api"
            (source / "clip.mov").write_bytes(original)

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            job = service.create_copy_job(source_path=str(source), destination_path=str(destination))
            wait_for_terminal_job(service, job["job_id"])
            (destination / "clip.mov").unlink()

            conn = service.require_conn()
            runtime = JobRuntimeService(conn)
            item = runtime.list_items(job["job_id"])[0]
            conn.execute(
                """
                UPDATE job_items
                SET status='failed',
                    error_code='read_error',
                    error_message='transient read failure',
                    failure_category='read_error',
                    severity='error',
                    retryable=1,
                    requires_user_action=0
                WHERE item_id=?
                """,
                (item["item_id"],),
            )
            conn.commit()

            app = FastAPI()
            app.include_router(
                create_jobs_router(
                    require_job_service=lambda: service.job_service(),
                    require_import_service=lambda: object(),
                    require_video_service=lambda: object(),
                    require_maintenance_service=lambda: object(),
                    run_detached=lambda _name, func: func(),
                    require_copy_job_service=lambda: service.copy_job_service(),
                )
            )
            client = TestClient(app)

            response = client.post(f"/api/jobs/{job['job_id']}/retry", json={"mode": "retry_all_retryable"})

            self.assertEqual(200, response.status_code, response.text)
            retry = response.json()
            self.assertEqual("copy_verify", retry["job_kind"])
            self.assertEqual(job["job_id"], retry["retry_of_job_id"])
            retry_finished = wait_for_terminal_job(service, retry["job_id"])
            self.assertEqual("completed", retry_finished["status"])
            self.assertEqual(original, (destination / "clip.mov").read_bytes())

    def test_destination_inside_source_is_rejected(self) -> None:
        with temporary_directory() as base:
            source = base / "source"
            destination = source / "destination"
            destination.mkdir(parents=True)

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            with self.assertRaises(ValueError):
                service.create_copy_job(source_path=str(source), destination_path=str(destination))


if __name__ == "__main__":
    unittest.main()
