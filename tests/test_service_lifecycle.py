from __future__ import annotations

import sqlite3
import threading
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.core.errors import LockedError
from backend.app.infrastructure.vector_store import InMemoryVectorStore
from backend.app.service import ArchiveService
from tests.scanner_fixtures import make_settings, temporary_directory


class RecordingEmbedder:
    model_id = "lifecycle-test"
    dim = 32

    def __init__(self, events: list[str] | None = None) -> None:
        self.events = events
        self.release_calls = 0
        self.on_release: Callable[[], None] | None = None

    def release(self) -> None:
        self.release_calls += 1
        if self.on_release is not None:
            self.on_release()
        if self.events is not None:
            self.events.append("embedder_release")


class FailingPreviewService:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    def cleanup_preview_cache(self) -> None:
        self.events.append("preview_cleanup")
        raise OSError("preview cleanup failed")


class FailingCollectionStore(InMemoryVectorStore):
    def ensure_collection(self, collection: str, dim: int) -> None:
        del collection, dim
        raise RuntimeError("collection unavailable")


class BlockingPreloadEmbedder(RecordingEmbedder):
    def __init__(self) -> None:
        super().__init__()
        self.preload_started = threading.Event()
        self.allow_preload_to_finish = threading.Event()
        self.release_started = threading.Event()

    def preload(self) -> None:
        self.preload_started.set()
        if not self.allow_preload_to_finish.wait(timeout=2):
            raise TimeoutError("test did not unblock preload")

    def release(self) -> None:
        self.release_started.set()
        super().release()


def make_service(base: Path, embedder: RecordingEmbedder) -> ArchiveService:
    service = ArchiveService(make_settings(base / "app_data"), InMemoryVectorStore())
    service.embedder = embedder
    return service


def assert_connection_closed(test_case: unittest.TestCase, conn: sqlite3.Connection) -> None:
    with test_case.assertRaises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")


class ArchiveServiceLifecycleTests(unittest.TestCase):
    def test_unlock_failure_closes_unpublished_database_connection(self) -> None:
        from backend.app import service as service_module

        with temporary_directory() as base_text:
            base = Path(base_text)
            opened_connections: list[sqlite3.Connection] = []
            original_connect = service_module.connect_database

            def record_connection(path: Path) -> sqlite3.Connection:
                conn = original_connect(path)
                opened_connections.append(conn)
                return conn

            service = ArchiveService(make_settings(base / "app_data"), FailingCollectionStore())
            self.addCleanup(service.close)
            with patch.object(service_module, "connect_database", side_effect=record_connection):
                with self.assertRaisesRegex(RuntimeError, "collection unavailable"):
                    service.unlock()

            self.assertFalse(service.unlocked)
            self.assertEqual(1, len(opened_connections))
            assert_connection_closed(self, opened_connections[0])

    def test_repeated_unlock_reuses_the_owned_connection(self) -> None:
        with temporary_directory() as base_text:
            service = make_service(Path(base_text), RecordingEmbedder())
            self.addCleanup(service.close)

            first_status = service.unlock()
            first_connection = service.require_conn()
            second_status = service.unlock()

            self.assertEqual(first_status, second_status)
            self.assertIs(first_connection, service.require_conn())
            service.close()
            assert_connection_closed(self, first_connection)

    def test_close_before_unlock_releases_embedder_and_is_terminal(self) -> None:
        with temporary_directory() as base_text:
            embedder = RecordingEmbedder()
            service = make_service(Path(base_text), embedder)

            service.close()

            self.assertFalse(service.unlocked)
            self.assertIsNone(service._conn)
            self.assertIsNone(service.embedder)
            self.assertEqual(1, embedder.release_calls)
            with self.assertRaisesRegex(RuntimeError, "ArchiveService is closed"):
                service.unlock()

    def test_close_after_unlock_closes_main_connection_and_clears_state(self) -> None:
        with temporary_directory() as base_text:
            embedder = RecordingEmbedder()
            service = make_service(Path(base_text), embedder)
            service.unlock()
            conn = service.require_conn()

            service.close()

            self.assertFalse(service.unlocked)
            self.assertIsNone(service._conn)
            self.assertEqual(1, embedder.release_calls)
            assert_connection_closed(self, conn)
            with self.assertRaises(LockedError):
                service.require_conn()

    def test_close_and_shutdown_are_idempotent(self) -> None:
        with temporary_directory() as base_text:
            embedder = RecordingEmbedder()
            service = make_service(Path(base_text), embedder)
            service.unlock()
            conn = service.require_conn()

            service.shutdown()
            service.close()
            service.shutdown()

            self.assertEqual(1, embedder.release_calls)
            assert_connection_closed(self, conn)

    def test_close_waits_for_active_preload_before_releasing_embedder(self) -> None:
        with temporary_directory() as base_text:
            embedder = BlockingPreloadEmbedder()
            service = make_service(Path(base_text), embedder)
            preload_thread = threading.Thread(target=service.preload_embedder)
            preload_thread.start()
            self.assertTrue(embedder.preload_started.wait(timeout=1))

            acquired = service._embedder_lock.acquire(blocking=False)
            if acquired:
                service._embedder_lock.release()
            self.assertFalse(acquired, "preload must own the embedder lifecycle lock")

            close_started = threading.Event()
            close_finished = threading.Event()

            def close_service() -> None:
                close_started.set()
                service.close()
                close_finished.set()

            close_thread = threading.Thread(target=close_service)
            close_thread.start()
            try:
                self.assertTrue(close_started.wait(timeout=1))
                self.assertFalse(close_finished.wait(timeout=0.1))
                self.assertFalse(embedder.release_started.is_set())
            finally:
                embedder.allow_preload_to_finish.set()
                preload_thread.join(timeout=1)
                close_thread.join(timeout=1)

            self.assertFalse(preload_thread.is_alive())
            self.assertFalse(close_thread.is_alive())
            self.assertTrue(close_finished.is_set())
            self.assertEqual(1, embedder.release_calls)
            self.assertIsNone(service.embedder)

    def test_fastapi_lifespan_closes_resources_when_preview_cleanup_fails(self) -> None:
        from backend.app import main

        with temporary_directory() as base_text:
            events: list[str] = []
            embedder = RecordingEmbedder(events)
            service = make_service(Path(base_text), embedder)
            test_app = main.create_app(service=service)
            service.unlock()
            conn = service.require_conn()
            failing_preview = FailingPreviewService(events)

            def record_database_state_at_model_release() -> None:
                assert_connection_closed(self, conn)
                events.append("database_closed")

            embedder.on_release = record_database_state_at_model_release

            with (
                patch.object(service, "import_preflight_service", return_value=failing_preview),
                patch("backend.app.app_host.lifecycle.traceback.print_exc") as print_exc,
            ):
                with TestClient(test_app):
                    self.assertTrue(service.unlocked)

            self.assertEqual(
                ["preview_cleanup", "database_closed", "embedder_release"],
                events,
            )
            self.assertEqual(1, embedder.release_calls)
            self.assertFalse(service.unlocked)
            assert_connection_closed(self, conn)
            print_exc.assert_called_once()


if __name__ == "__main__":
    unittest.main()
