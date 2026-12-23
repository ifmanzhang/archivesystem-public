from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sqlite3
import threading
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.app_host.composition import AppContainer, create_app, get_app_container
from backend.app.app_host.request_drain import APPLICATION_DRAINING_DETAIL
from backend.app.domains.jobs.job_service import JobService
from backend.app.infrastructure.vector_store import InMemoryVectorStore
from backend.app.service import ArchiveService
from tests.scanner_fixtures import make_settings, temporary_directory


class AppCompositionTests(unittest.TestCase):
    def test_factory_injects_settings_service_and_vector_store(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            settings = make_settings(base / "app_data")
            store = InMemoryVectorStore()
            app = create_app(settings=settings, vector_store=store)
            container = get_app_container(app)

            self.assertIs(settings, container.settings)
            self.assertIs(store, container.service.vector_store)

            injected_service = ArchiveService(make_settings(base / "second_app_data"), InMemoryVectorStore())
            self.addCleanup(injected_service.close)
            injected_app = create_app(service=injected_service)
            self.assertIs(injected_service, get_app_container(injected_app).service)

            container.shutdown(timeout_seconds=0)
            get_app_container(injected_app).shutdown(timeout_seconds=0)

    def test_factory_rejects_hot_migration_from_an_unlocked_service_runner(self) -> None:
        with temporary_directory() as base_text:
            service = ArchiveService(make_settings(Path(base_text) / "app_data"), InMemoryVectorStore())
            self.addCleanup(service.close)
            service.unlock()

            with self.assertRaisesRegex(RuntimeError, "cannot replace background task ownership"):
                create_app(service=service)

    def test_factory_rejects_overrides_when_a_complete_container_is_supplied(self) -> None:
        with temporary_directory() as base_text:
            service = ArchiveService(make_settings(Path(base_text) / "app_data"), InMemoryVectorStore())
            self.addCleanup(service.close)
            container = AppContainer(settings=service.settings, service=service)

            with self.assertRaisesRegex(ValueError, "container cannot be combined"):
                create_app(container=container, task_shutdown_timeout_seconds=0.25)

            container.shutdown(timeout_seconds=0)

    def test_two_apps_keep_service_and_settings_state_isolated(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            first_settings = replace(
                make_settings(base / "first"),
                qdrant_collection="first_collection",
                model_id="first_model",
            )
            second_settings = replace(
                make_settings(base / "second"),
                qdrant_collection="second_collection",
                model_id="second_model",
            )
            first_app = create_app(settings=first_settings, vector_store=InMemoryVectorStore())
            second_app = create_app(settings=second_settings, vector_store=InMemoryVectorStore())
            first_container = get_app_container(first_app)
            second_container = get_app_container(second_app)

            self.assertIsNot(first_container, second_container)
            self.assertIsNot(first_container.service, second_container.service)
            self.assertIsNot(first_container.background_tasks, second_container.background_tasks)

            with TestClient(first_app) as first_client, TestClient(second_app) as second_client:
                self.assertEqual(200, first_client.post("/api/unlock", json={"passphrase": None}).status_code)
                first_status = first_client.get("/api/status").json()
                second_status = second_client.get("/api/status").json()

                self.assertTrue(first_status["unlocked"])
                self.assertFalse(second_status["unlocked"])
                self.assertEqual("first_collection", first_status["qdrant_collection"])
                self.assertEqual("second_collection", second_status["qdrant_collection"])

            self.assertTrue(first_container.resources_closed)
            self.assertTrue(second_container.resources_closed)

    def test_one_app_lifespan_does_not_close_another_app_container(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            first_app = create_app(settings=make_settings(base / "first"), vector_store=InMemoryVectorStore())
            second_app = create_app(settings=make_settings(base / "second"), vector_store=InMemoryVectorStore())
            first_container = get_app_container(first_app)
            second_container = get_app_container(second_app)

            with TestClient(first_app):
                self.assertFalse(first_container.resources_closed)
                self.assertFalse(second_container.resources_closed)

            self.assertTrue(first_container.resources_closed)
            self.assertFalse(second_container.resources_closed)
            self.assertTrue(second_container.background_tasks.accepting)
            second_container.shutdown(timeout_seconds=0)

    def test_closed_container_cannot_be_started_again(self) -> None:
        with temporary_directory() as base_text:
            app = create_app(
                settings=make_settings(Path(base_text) / "app_data"),
                vector_store=InMemoryVectorStore(),
            )
            container = get_app_container(app)

            container.start()
            container.shutdown(timeout_seconds=0)

            with self.assertRaisesRegex(RuntimeError, "cannot be restarted"):
                container.start()

    def test_invalid_shutdown_timeout_does_not_start_draining(self) -> None:
        with temporary_directory() as base_text:
            service = ArchiveService(make_settings(Path(base_text) / "app_data"), InMemoryVectorStore())
            self.addCleanup(service.close)
            container = AppContainer(settings=service.settings, service=service)

            with self.assertRaisesRegex(ValueError, "non-negative"):
                container.shutdown(timeout_seconds=-1)

            self.assertTrue(container.background_tasks.accepting)
            self.assertTrue(container.background_tasks.accepting_requests)
            container.shutdown(timeout_seconds=0)

    def test_task_timeout_defers_database_close_until_worker_finishes(self) -> None:
        with temporary_directory() as base_text:
            service = ArchiveService(make_settings(Path(base_text) / "app_data"), InMemoryVectorStore())
            self.addCleanup(service.close)
            container = AppContainer(
                settings=service.settings,
                service=service,
                task_shutdown_timeout_seconds=0.01,
            )
            service.unlock()
            conn = service.require_conn()
            started = threading.Event()
            release = threading.Event()

            def use_database_until_released() -> None:
                started.set()
                release.wait()
                conn.execute("SELECT 1").fetchone()

            container.background_tasks.run("database-user", use_database_until_released)
            self.assertTrue(started.wait(timeout=1))

            with self.assertLogs("backend.app.app_host.composition", level="WARNING"):
                report = container.shutdown()

            self.assertTrue(report.task_wait_timed_out)
            self.assertTrue(report.cleanup_deferred)
            self.assertFalse(report.resources_closed)
            self.assertTrue(service.unlocked)
            conn.execute("SELECT 1").fetchone()

            release.set()
            self.assertTrue(container.wait_for_resources_closed(timeout_seconds=1))
            self.assertFalse(service.unlocked)
            with self.assertRaises(sqlite3.ProgrammingError):
                conn.execute("SELECT 1")
            final_report = container.last_shutdown_report
            self.assertIsNotNone(final_report)
            assert final_report is not None
            self.assertTrue(final_report.resources_closed)
            self.assertFalse(final_report.cleanup_deferred)
            self.assertTrue(final_report.task_wait_timed_out)

    def test_shutdown_prepare_drains_inflight_requests_and_rejects_new_ones(self) -> None:
        with temporary_directory() as base_text:
            service = ArchiveService(make_settings(Path(base_text) / "app_data"), InMemoryVectorStore())
            self.addCleanup(service.close)
            app = create_app(service=service, task_shutdown_timeout_seconds=0.01)
            service.unlock()
            conn = service.require_conn()
            started = threading.Event()
            release = threading.Event()
            responses = []

            def blocking_compute_status() -> dict[str, bool]:
                started.set()
                release.wait()
                conn.execute("SELECT 1").fetchone()
                return {"ok": True}

            with patch(
                "backend.app.app_host.composition.compute_status",
                side_effect=blocking_compute_status,
            ):
                with TestClient(app) as client:
                    request_thread = threading.Thread(
                        target=lambda: responses.append(client.get("/api/status")),
                    )
                    request_thread.start()
                    try:
                        self.assertTrue(started.wait(timeout=1))
                        with self.assertLogs("backend.app.app_host.composition", level="WARNING"):
                            shutdown_response = client.post("/api/shutdown/prepare")

                        self.assertEqual(200, shutdown_response.status_code)
                        self.assertTrue(service.unlocked)
                        rejected = client.get("/api/status")
                        self.assertEqual(503, rejected.status_code)
                        self.assertEqual({"detail": APPLICATION_DRAINING_DETAIL}, rejected.json())
                    finally:
                        release.set()
                        request_thread.join(timeout=1)

                    self.assertFalse(request_thread.is_alive())
                    self.assertEqual(1, len(responses))
                    self.assertEqual(200, responses[0].status_code, responses[0].text)
                    container = get_app_container(app)
                    self.assertTrue(container.wait_for_resources_closed(timeout_seconds=1))

            with self.assertRaises(sqlite3.ProgrammingError):
                conn.execute("SELECT 1")

    def test_shutdown_prepare_closes_job_event_stream_before_resource_cleanup(self) -> None:
        with temporary_directory() as base_text:
            service = ArchiveService(make_settings(Path(base_text) / "app_data"), InMemoryVectorStore())
            self.addCleanup(service.close)
            app = create_app(service=service)
            service.unlock()
            stream_polled = threading.Event()
            responses = []

            def list_jobs(_service: JobService, **_kwargs) -> list[dict]:
                stream_polled.set()
                return []

            with patch.object(JobService, "list_runtime_jobs", new=list_jobs):
                with TestClient(app) as client:
                    stream_thread = threading.Thread(
                        target=lambda: responses.append(client.get("/api/jobs/events")),
                    )
                    stream_thread.start()
                    self.assertTrue(stream_polled.wait(timeout=1))

                    shutdown_response = client.post("/api/shutdown/prepare")
                    stream_thread.join(timeout=2)

                    self.assertEqual(200, shutdown_response.status_code)
                    self.assertFalse(stream_thread.is_alive())
                    self.assertEqual(1, len(responses))
                    self.assertEqual(200, responses[0].status_code)
                    report = get_app_container(app).last_shutdown_report
                    self.assertIsNotNone(report)
                    assert report is not None
                    self.assertFalse(report.task_wait_timed_out)
                    self.assertTrue(report.resources_closed)

    def test_copy_worker_is_owned_before_database_shutdown(self) -> None:
        with temporary_directory() as base_text:
            service = ArchiveService(make_settings(Path(base_text) / "app_data"), InMemoryVectorStore())
            self.addCleanup(service.close)
            container = AppContainer(
                settings=service.settings,
                service=service,
                task_shutdown_timeout_seconds=0.01,
            )
            service.unlock()
            conn = service.require_conn()
            copy_jobs = service.copy_job_service()
            started = threading.Event()
            release = threading.Event()

            def run_copy_worker(_job_id: str) -> None:
                started.set()
                release.wait()
                conn.execute("SELECT 1").fetchone()

            with patch.object(copy_jobs, "run_job", side_effect=run_copy_worker):
                copy_jobs.start_worker("owned-copy-job")
                self.assertTrue(started.wait(timeout=1))
                with self.assertLogs("backend.app.app_host.composition", level="WARNING"):
                    report = container.shutdown()

                self.assertTrue(report.task_wait_timed_out)
                self.assertTrue(service.unlocked)
                self.assertTrue(any(task.name == "copy-verify-owned-copy-job" for task in report.background_tasks.active_tasks))
                release.set()
                self.assertTrue(container.wait_for_resources_closed(timeout_seconds=1))

            with self.assertRaises(sqlite3.ProgrammingError):
                conn.execute("SELECT 1")

    def test_startup_maintenance_is_owned_before_database_shutdown(self) -> None:
        with temporary_directory() as base_text:
            service = ArchiveService(make_settings(Path(base_text) / "app_data"), InMemoryVectorStore())
            self.addCleanup(service.close)
            container = AppContainer(
                settings=service.settings,
                service=service,
                task_shutdown_timeout_seconds=0.01,
            )
            started = threading.Event()
            release = threading.Event()
            conn_holder: list[sqlite3.Connection] = []

            def run_maintenance() -> None:
                started.set()
                release.wait()
                conn_holder[0].execute("SELECT 1").fetchone()

            with (
                patch.object(service._startup_maintenance._cancelled, "wait", return_value=False),
                patch.object(service._startup_maintenance, "run_once", side_effect=run_maintenance),
            ):
                service.unlock()
                conn = service.require_conn()
                conn_holder.append(conn)
                self.assertTrue(started.wait(timeout=1))
                with self.assertLogs("backend.app.app_host.composition", level="WARNING"):
                    report = container.shutdown()

                self.assertTrue(report.task_wait_timed_out)
                self.assertTrue(any(task.name == "startup-maintenance" for task in report.background_tasks.active_tasks))
                self.assertTrue(service.unlocked)
                release.set()
                self.assertTrue(container.wait_for_resources_closed(timeout_seconds=1))

            with self.assertRaises(sqlite3.ProgrammingError):
                conn.execute("SELECT 1")

    def test_preload_finishes_before_preview_cleanup_and_service_shutdown(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            settings = replace(
                make_settings(base / "app_data"),
                embedding_backend="openclip",
                openclip_cache_dir=base / "models",
            )
            service = ArchiveService(settings, InMemoryVectorStore())
            self.addCleanup(service.close)
            container = AppContainer(settings=settings, service=service, task_shutdown_timeout_seconds=0.01)
            events: list[str] = []
            preload_started = threading.Event()
            release_preload = threading.Event()
            original_shutdown = service.shutdown

            class PreviewCleanup:
                def cleanup_preview_cache(self) -> None:
                    events.append("preview_cleanup")

            def preload() -> None:
                events.append("preload_start")
                preload_started.set()
                release_preload.wait()
                events.append("preload_end")

            def shutdown() -> None:
                events.append("service_shutdown")
                original_shutdown()

            with (
                patch.object(service, "preload_embedder", side_effect=preload),
                patch.object(service, "import_preflight_service", return_value=PreviewCleanup()),
                patch.object(service, "shutdown", side_effect=shutdown),
            ):
                container.start()
                self.assertTrue(preload_started.wait(timeout=1))
                with self.assertLogs("backend.app.app_host.composition", level="WARNING"):
                    report = container.shutdown()

                self.assertTrue(report.task_wait_timed_out)
                self.assertEqual(["preload_start"], events)
                release_preload.set()
                self.assertTrue(container.wait_for_resources_closed(timeout_seconds=1))

            self.assertEqual(
                ["preload_start", "preload_end", "preview_cleanup", "service_shutdown"],
                events,
            )

    def test_preload_failure_is_visible_in_the_task_registry(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            settings = replace(
                make_settings(base / "app_data"),
                embedding_backend="openclip",
                openclip_cache_dir=base / "models",
            )
            service = ArchiveService(settings, InMemoryVectorStore())
            self.addCleanup(service.close)
            container = AppContainer(settings=settings, service=service)

            with (
                patch.object(service, "preload_embedder", side_effect=RuntimeError("preload failed")),
                self.assertLogs("backend.app.app_host.background_tasks", level="ERROR"),
            ):
                container.start()
                report = container.shutdown()

            self.assertEqual(1, report.background_tasks.failed_total)
            preload = next(task for task in container.background_tasks.snapshots() if task.name == "openclip-preload")
            self.assertEqual("failed", preload.status)
            self.assertEqual("RuntimeError: preload failed", preload.error)


if __name__ == "__main__":
    unittest.main()
