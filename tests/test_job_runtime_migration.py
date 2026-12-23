from __future__ import annotations

from pathlib import Path
import hashlib
import json
import shutil
import sqlite3
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend.app.infrastructure.sqlite.database import connect_database, init_schema
from backend.app.infrastructure.sqlite.legacy_job_rollback import restore_legacy_job_tables
from backend.app.infrastructure.sqlite.migration_ledger import NumberedMigration, run_numbered_migrations
from backend.app.infrastructure.sqlite.migrations import NUMBERED_MIGRATIONS, RETIRED_MIGRATIONS
from backend.app.infrastructure.sqlite.schema_assets import ASSET_SCHEMA
from backend.app.infrastructure.sqlite.schema_core import CORE_SCHEMA
from backend.app.infrastructure.sqlite.schema_jobs import LEGACY_JOB_SCHEMA
from backend.app.infrastructure.sqlite.schema_relink import RELINK_SCHEMA
from backend.app.infrastructure.sqlite.schema_storage import STORAGE_SCHEMA
from backend.app.infrastructure.sqlite.schema_video import VIDEO_SCHEMA
from backend.app.infrastructure.sqlite.transactions import transaction


SANDBOX_TMP = Path(".test_tmp").resolve()
LEGACY_SCHEMA = "\n\n".join(
    (CORE_SCHEMA, ASSET_SCHEMA, VIDEO_SCHEMA, LEGACY_JOB_SCHEMA, STORAGE_SCHEMA, RELINK_SCHEMA)
)


class JobRuntimeMigrationTest(unittest.TestCase):
    def setUp(self) -> None:
        SANDBOX_TMP.mkdir(parents=True, exist_ok=True)
        self.tmp = SANDBOX_TMP / f"job-runtime-migration-{uuid4().hex}"
        self.tmp.mkdir()
        self.db_path = self.tmp / "archive.db"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_legacy_database_backfills_and_retires_all_legacy_tables(self) -> None:
        conn = self._legacy_connection()
        try:
            self._insert_legacy_job(conn, status="completed", processed_files=2, failed_files=1, skipped_files=1)
            self._insert_legacy_item(conn, status="running")
            self._insert_legacy_event(conn)
            conn.commit()

            init_schema(conn)

            job = conn.execute("SELECT * FROM jobs WHERE job_id='legacy-job'").fetchone()
            item = conn.execute("SELECT * FROM job_items WHERE item_id='legacy-item'").fetchone()
            event = conn.execute("SELECT * FROM job_events WHERE event_id='legacy-event'").fetchone()
            migration = conn.execute(
                "SELECT diagnostic_json FROM schema_migrations WHERE version=59001"
            ).fetchone()
            tables = self._tables(conn)
        finally:
            conn.close()

        self.assertEqual("scan", job["job_kind"])
        self.assertEqual("completed", job["status"])
        self.assertEqual(3, job["processed_items"])
        self.assertEqual(1, job["success_items"])
        self.assertEqual("succeeded", item["status"])
        self.assertEqual("pause_requested", event["event_type"])
        self.assertEqual("legacy-migration", event["actor"])
        self.assertTrue({"scan_jobs", "scan_job_items", "job_lifecycle_events"}.isdisjoint(tables))
        diagnostic = json.loads(migration["diagnostic_json"])
        self.assertEqual(1, diagnostic["inserted_jobs"])
        self.assertEqual(1, diagnostic["settled_items"])

    def test_stranded_copy_event_is_retired_before_scan_backfill(self) -> None:
        conn = self._legacy_connection()
        try:
            self._insert_legacy_job(conn)
            self._insert_legacy_event(conn)
            conn.execute(
                """
                INSERT INTO job_lifecycle_events(
                  event_id, job_kind, job_id, action, previous_status, next_status
                )
                VALUES (
                  'stranded-copy-event', 'copy', 'retired-copy-job',
                  'worker_started', 'created', 'running'
                )
                """
            )
            copy_retirement = next(item for item in NUMBERED_MIGRATIONS if item.version == 58001)
            conn.execute(
                """
                INSERT INTO schema_migrations(version, name, checksum, diagnostic_json)
                VALUES (?, ?, ?, '{}')
                """,
                (copy_retirement.version, copy_retirement.name, copy_retirement.checksum),
            )
            conn.commit()

            init_schema(conn)

            cleanup = json.loads(
                conn.execute(
                    "SELECT diagnostic_json FROM schema_migrations WHERE version=58002"
                ).fetchone()["diagnostic_json"]
            )
            scan_event = conn.execute(
                "SELECT event_id FROM job_events WHERE event_id='legacy-event'"
            ).fetchone()
            stranded_event = conn.execute(
                "SELECT event_id FROM job_events WHERE event_id='stranded-copy-event'"
            ).fetchone()
            tables = self._tables(conn)
        finally:
            conn.close()

        self.assertEqual(1, cleanup["retired_copy_lifecycle_events"])
        self.assertIsNotNone(scan_event)
        self.assertIsNone(stranded_event)
        self.assertTrue({"scan_jobs", "scan_job_items", "job_lifecycle_events"}.isdisjoint(tables))

    def test_legacy_scan_and_cluster_counts_are_normalized_and_rollback_restores_wire_semantics(self) -> None:
        conn = self._legacy_connection()
        try:
            conn.executemany(
                """
                INSERT INTO scan_jobs(
                  job_id, root_id, job_type, status, scan_phase, total_files,
                  processed_files, skipped_files, failed_files, progress_json
                )
                VALUES (?, 'root-1', ?, 'completed', 'completed', ?, ?, ?, 0, ?)
                """,
                [
                    ("scan-counts", "scan", 15, 10, 5, "{}"),
                    (
                        "cluster-counts",
                        "image_cluster",
                        10,
                        8,
                        3,
                        '{"vector_images":8,"clustered_images":7,"singleton_images":1,"missing_vectors":2}',
                    ),
                ],
            )
            conn.commit()

            init_schema(conn)
            canonical = {
                row["job_id"]: dict(row)
                for row in conn.execute(
                    "SELECT job_id, total_items, processed_items, success_items, failed_items, skipped_items FROM jobs"
                ).fetchall()
            }
            self.assertEqual(
                {
                    "job_id": "scan-counts",
                    "total_items": 15,
                    "processed_items": 15,
                    "success_items": 10,
                    "failed_items": 0,
                    "skipped_items": 5,
                },
                canonical["scan-counts"],
            )
            self.assertEqual(
                {
                    "job_id": "cluster-counts",
                    "total_items": 10,
                    "processed_items": 10,
                    "success_items": 7,
                    "failed_items": 0,
                    "skipped_items": 3,
                },
                canonical["cluster-counts"],
            )

            restore_legacy_job_tables(conn)
            legacy_processed = {
                row["job_id"]: row["processed_files"]
                for row in conn.execute(
                    "SELECT job_id, processed_files FROM scan_jobs WHERE job_id IN ('scan-counts', 'cluster-counts')"
                ).fetchall()
            }
            self.assertEqual({"scan-counts": 10, "cluster-counts": 8}, legacy_processed)

            init_schema(conn)
            round_trip = {
                row["job_id"]: (row["processed_items"], row["success_items"], row["skipped_items"])
                for row in conn.execute(
                    "SELECT job_id, processed_items, success_items, skipped_items FROM jobs"
                ).fetchall()
            }
            self.assertEqual((15, 10, 5), round_trip["scan-counts"])
            self.assertEqual((10, 7, 3), round_trip["cluster-counts"])
        finally:
            conn.close()

    def test_mixed_database_keeps_canonical_values_and_deduplicates_logical_rows(self) -> None:
        conn = self._legacy_connection(include_runtime=True)
        try:
            self._insert_legacy_job(conn, status="failed", error_message="legacy drift")
            self._insert_legacy_item(conn, status="failed")
            self._insert_legacy_event(conn)
            conn.execute(
                """
                INSERT INTO jobs(job_id, job_kind, status, phase, root_id, error_message)
                VALUES ('legacy-job', 'scan', 'queued', 'canonical-planning', 'root-1', NULL)
                """
            )
            conn.execute(
                """
                INSERT INTO job_items(item_id, job_id, stage, status, asset_id, relative_path)
                VALUES ('canonical-item', 'legacy-job', 'scan', 'running', 'asset-1', 'a.jpg')
                """
            )
            conn.execute(
                """
                INSERT INTO job_events(
                  event_id, job_id, event_type, previous_status, next_status, actor
                )
                VALUES ('canonical-event', 'legacy-job', 'pause_requested', 'running', 'pausing', 'user')
                """
            )
            conn.commit()

            init_schema(conn)

            job = conn.execute("SELECT status, phase, error_message FROM jobs WHERE job_id='legacy-job'").fetchone()
            item_count = conn.execute("SELECT COUNT(*) AS count FROM job_items WHERE job_id='legacy-job'").fetchone()["count"]
            event_count = conn.execute(
                "SELECT COUNT(*) AS count FROM job_events WHERE job_id='legacy-job' AND event_type='pause_requested'"
            ).fetchone()["count"]
            diagnostic = json.loads(
                conn.execute("SELECT diagnostic_json FROM schema_migrations WHERE version=59001").fetchone()["diagnostic_json"]
            )
        finally:
            conn.close()

        self.assertEqual({"status": "queued", "phase": "canonical-planning", "error_message": "legacy drift"}, dict(job))
        self.assertEqual(1, item_count)
        self.assertEqual(1, event_count)
        self.assertEqual(1, diagnostic["merged_jobs"])
        self.assertEqual(1, diagnostic["deduplicated_items"])
        self.assertEqual(1, diagnostic["deduplicated_events"])

    def test_item_cross_claim_rolls_back_data_and_both_migration_ledgers(self) -> None:
        conn = self._legacy_connection(include_runtime=True)
        try:
            self._insert_legacy_job(conn)
            conn.execute(
                """
                INSERT INTO scan_job_items(
                  item_id, job_id, asset_id, relative_path, stage, status,
                  total_units, processed_units, diagnostic_json
                )
                VALUES ('claimed-item', 'legacy-job', 'asset-1', 'a.jpg', 'scan', 'pending', 1, 0, '{}')
                """
            )
            conn.execute(
                "INSERT INTO jobs(job_id, job_kind, status, phase, root_id) VALUES ('legacy-job', 'scan', 'queued', 'planning', 'root-1')"
            )
            conn.execute(
                """
                INSERT INTO job_items(item_id, job_id, stage, status, relative_path)
                VALUES ('claimed-item', 'legacy-job', 'scan', 'pending', 'claimed-by-id.raw')
                """
            )
            conn.execute(
                """
                INSERT INTO job_items(item_id, job_id, stage, status, asset_id, relative_path)
                VALUES ('logical-item', 'legacy-job', 'scan', 'running', 'asset-1', 'a.jpg')
                """
            )
            conn.commit()
            before = self._canonical_rows(conn)

            with self.assertRaisesRegex(ValueError, "item cross-claim"):
                init_schema(conn)

            self.assertEqual(before, self._canonical_rows(conn))
            self.assertTrue({"scan_jobs", "scan_job_items", "job_lifecycle_events"}.issubset(self._tables(conn)))
            self.assertTrue({59001, 59002}.isdisjoint(self._migration_versions(conn)))
        finally:
            conn.close()

    def test_event_cross_claim_rolls_back_data_and_both_migration_ledgers(self) -> None:
        conn = self._legacy_connection(include_runtime=True)
        try:
            self._insert_legacy_job(conn)
            conn.execute(
                """
                INSERT INTO job_lifecycle_events(
                  event_id, job_kind, job_id, action, previous_status, next_status, diagnostic_json
                )
                VALUES ('claimed-event', 'scan', 'legacy-job', 'pause_requested', 'running', 'pausing', '{}')
                """
            )
            conn.execute(
                "INSERT INTO jobs(job_id, job_kind, status, phase, root_id) VALUES ('legacy-job', 'scan', 'queued', 'planning', 'root-1')"
            )
            conn.execute(
                """
                INSERT INTO job_events(event_id, job_id, event_type, previous_status, next_status, actor)
                VALUES ('claimed-event', 'legacy-job', 'started', 'queued', 'running', 'worker')
                """
            )
            conn.execute(
                """
                INSERT INTO job_events(event_id, job_id, event_type, previous_status, next_status, actor)
                VALUES ('logical-event', 'legacy-job', 'pause_requested', 'running', 'pausing', 'user')
                """
            )
            conn.commit()
            before = self._canonical_rows(conn)

            with self.assertRaisesRegex(ValueError, "event cross-claim"):
                init_schema(conn)

            self.assertEqual(before, self._canonical_rows(conn))
            self.assertTrue({"scan_jobs", "scan_job_items", "job_lifecycle_events"}.issubset(self._tables(conn)))
            self.assertTrue({59001, 59002}.isdisjoint(self._migration_versions(conn)))
        finally:
            conn.close()

    def test_contradictory_legacy_counts_fail_atomically_for_each_job_family(self) -> None:
        cases = (
            ("scan", 3, 3, 0, 1, "{}"),
            ("metadata", 3, 1, 1, 1, "{}"),
            (
                "image_cluster",
                2,
                2,
                0,
                0,
                '{"clustered_images":2,"missing_vectors":1,"singleton_images":0}',
            ),
            ("scan", 0, 0, 0, 1, "{}"),
        )
        for index, (job_kind, total, processed, failed, skipped, progress) in enumerate(cases):
            with self.subTest(job_kind=job_kind, index=index):
                path = self.tmp / f"invalid-counts-{index}.db"
                conn = connect_database(path)
                try:
                    conn.executescript(LEGACY_SCHEMA)
                    self._insert_root_and_asset(conn)
                    conn.execute(
                        """
                        INSERT INTO scan_jobs(
                          job_id, root_id, job_type, status, scan_phase,
                          total_files, processed_files, failed_files, skipped_files, progress_json
                        )
                        VALUES ('invalid-counts', 'root-1', ?, 'completed', 'completed', ?, ?, ?, ?, ?)
                        """,
                        (job_kind, total, processed, failed, skipped, progress),
                    )
                    conn.commit()

                    with self.assertRaisesRegex(ValueError, "contradictory legacy job counts"):
                        init_schema(conn)

                    self.assertIn("scan_jobs", self._tables(conn))
                    self.assertNotIn("jobs", self._tables(conn))
                    self.assertTrue({59001, 59002}.isdisjoint(self._migration_versions(conn)))
                    self.assertEqual(
                        1,
                        conn.execute("SELECT COUNT(*) AS count FROM scan_jobs WHERE job_id='invalid-counts'").fetchone()[
                            "count"
                        ],
                    )
                finally:
                    conn.close()

    def test_mixed_database_rejects_preexisting_identityless_canonical_item(self) -> None:
        conn = self._legacy_connection(include_runtime=True)
        try:
            for trigger in (
                "trg_job_items_require_identity_insert",
                "trg_job_items_require_identity_update",
                "trg_job_items_preserve_detached_asset_identity",
            ):
                conn.execute(f"DROP TRIGGER IF EXISTS {trigger}")
            conn.execute(
                "INSERT INTO jobs(job_id, job_kind, status, phase, root_id) VALUES ('identityless-job', 'scan', 'queued', 'queued', 'root-1')"
            )
            conn.execute(
                "INSERT INTO job_items(item_id, job_id, stage, status) VALUES ('identityless-item', 'identityless-job', 'scan', 'pending')"
            )
            conn.commit()

            with self.assertRaisesRegex(ValueError, "no logical identity"):
                init_schema(conn)

            self.assertIn("scan_jobs", self._tables(conn))
            self.assertIsNone(
                conn.execute("SELECT 1 FROM schema_migrations WHERE version=59001").fetchone()
            )
            self.assertEqual(
                1,
                conn.execute("SELECT COUNT(*) AS count FROM job_items WHERE item_id='identityless-item'").fetchone()["count"],
            )
        finally:
            conn.close()

    def test_unknown_legacy_status_rolls_back_schema_data_and_ledger(self) -> None:
        conn = self._legacy_connection()
        try:
            self._insert_legacy_job(conn, status="mystery")
            conn.commit()

            with self.assertRaisesRegex(ValueError, "unknown legacy scan job status"):
                init_schema(conn)

            self.assertNotIn("jobs", self._tables(conn))
            self.assertIn("scan_jobs", self._tables(conn))
            self.assertIsNone(conn.execute("SELECT 1 FROM schema_migrations WHERE version=59001").fetchone())
            self.assertFalse(conn.in_transaction)
        finally:
            conn.close()

    def test_ambiguous_canonical_item_identity_fails_fast_without_retiring_legacy(self) -> None:
        conn = self._legacy_connection(include_runtime=True)
        try:
            self._insert_legacy_job(conn)
            self._insert_legacy_item(conn)
            conn.execute(
                "INSERT INTO jobs(job_id, job_kind, status, phase, root_id) VALUES ('legacy-job', 'scan', 'queued', 'planning', 'root-1')"
            )
            for item_id in ("canonical-a", "canonical-b"):
                conn.execute(
                    "INSERT INTO job_items(item_id, job_id, stage, status, asset_id, relative_path) VALUES (?, 'legacy-job', 'scan', 'pending', 'asset-1', 'a.jpg')",
                    (item_id,),
                )
            conn.commit()

            with self.assertRaisesRegex(ValueError, "duplicate canonical job item asset identity"):
                init_schema(conn)

            self.assertIn("scan_jobs", self._tables(conn))
            self.assertEqual(2, conn.execute("SELECT COUNT(*) AS count FROM job_items").fetchone()["count"])
            self.assertIsNone(conn.execute("SELECT 1 FROM schema_migrations WHERE version=59001").fetchone())
        finally:
            conn.close()

    def test_failure_after_job_copy_rolls_back_every_migration_phase_and_can_retry(self) -> None:
        conn = self._legacy_connection()
        try:
            self._insert_legacy_job(conn)
            self._insert_legacy_item(conn)
            conn.commit()
            with patch(
                "backend.app.infrastructure.sqlite.migrations_job_single_track._migrate_items",
                side_effect=RuntimeError("item migration failpoint"),
            ):
                with self.assertRaisesRegex(RuntimeError, "item migration failpoint"):
                    init_schema(conn)

            self.assertNotIn("jobs", self._tables(conn))
            self.assertIn("scan_jobs", self._tables(conn))
            self.assertIsNone(conn.execute("SELECT 1 FROM schema_migrations WHERE version=59001").fetchone())

            init_schema(conn)
            self.assertNotIn("scan_jobs", self._tables(conn))
            self.assertEqual(1, conn.execute("SELECT COUNT(*) AS count FROM jobs").fetchone()["count"])
        finally:
            conn.close()

    def test_retirement_failpoint_rolls_back_backfill_and_ledger_as_one_unit(self) -> None:
        conn = self._legacy_connection()
        try:
            self._insert_legacy_job(conn)
            conn.commit()
            with patch(
                "backend.app.infrastructure.sqlite.migrations_job_single_track._validate_parity",
                side_effect=RuntimeError("parity failpoint"),
            ):
                with self.assertRaisesRegex(RuntimeError, "parity failpoint"):
                    init_schema(conn)

            self.assertNotIn("jobs", self._tables(conn))
            self.assertIn("scan_jobs", self._tables(conn))
            self.assertIsNone(conn.execute("SELECT 1 FROM schema_migrations WHERE version>=59001").fetchone())
        finally:
            conn.close()

    def test_oldest_supported_scan_schema_is_upgraded_before_backfill(self) -> None:
        conn = self._legacy_connection()
        try:
            conn.execute("DROP TABLE scan_job_items")
            conn.execute("DROP TABLE job_lifecycle_events")
            conn.execute("DROP TABLE scan_jobs")
            conn.execute(
                """
                CREATE TABLE scan_jobs (
                  job_id TEXT PRIMARY KEY,
                  root_id TEXT NOT NULL REFERENCES library_roots(root_id) ON DELETE CASCADE,
                  status TEXT NOT NULL,
                  total_files INTEGER NOT NULL DEFAULT 0,
                  processed_files INTEGER NOT NULL DEFAULT 0,
                  created_assets INTEGER NOT NULL DEFAULT 0,
                  updated_assets INTEGER NOT NULL DEFAULT 0,
                  skipped_files INTEGER NOT NULL DEFAULT 0,
                  error_message TEXT,
                  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                  started_at TEXT,
                  finished_at TEXT
                )
                """
            )
            conn.execute("INSERT INTO scan_jobs(job_id, root_id, status) VALUES ('old-job', 'root-1', 'completed')")
            conn.commit()

            init_schema(conn)
            row = conn.execute("SELECT job_kind, phase, status FROM jobs WHERE job_id='old-job'").fetchone()
        finally:
            conn.close()

        self.assertEqual({"job_kind": "scan", "phase": "processing", "status": "completed"}, dict(row))

    def test_fresh_and_repeated_initialization_is_a_noop_for_job_data(self) -> None:
        conn = connect_database(self.db_path)
        try:
            init_schema(conn)
            init_schema(conn)
            versions = conn.execute(
                "SELECT version, COUNT(*) AS count FROM schema_migrations WHERE version IN (59001,59002) GROUP BY version"
            ).fetchall()
            self.assertEqual([{"version": 59001, "count": 1}, {"version": 59002, "count": 1}], [dict(row) for row in versions])
            self.assertEqual(0, conn.execute("SELECT COUNT(*) AS count FROM jobs").fetchone()["count"])
            self.assertTrue({"scan_jobs", "scan_job_items", "job_lifecycle_events"}.isdisjoint(self._tables(conn)))
        finally:
            conn.close()

    def test_partial_unique_indexes_reject_repeated_asset_and_path_identities(self) -> None:
        conn = connect_database(self.db_path)
        try:
            init_schema(conn)
            self._insert_root_and_asset(conn)
            conn.execute(
                "INSERT INTO jobs(job_id, job_kind, status, phase, root_id) VALUES ('job-1', 'scan', 'queued', 'planning', 'root-1')"
            )
            conn.execute(
                "INSERT INTO job_items(item_id, job_id, stage, status, asset_id, relative_path) VALUES ('asset-a', 'job-1', 'scan', 'pending', 'asset-1', 'a.jpg')"
            )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO job_items(item_id, job_id, stage, status, asset_id, relative_path) VALUES ('asset-b', 'job-1', 'scan', 'pending', 'asset-1', 'renamed.jpg')"
                )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO job_items(item_id, job_id, stage, status, relative_path) VALUES ('path-for-asset', 'job-1', 'scan', 'pending', 'a.jpg')"
                )
            conn.execute(
                "INSERT INTO job_items(item_id, job_id, stage, status, relative_path) VALUES ('path-a', 'job-1', 'scan', 'pending', 'missing.raw')"
            )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO job_items(item_id, job_id, stage, status, relative_path) VALUES ('path-b', 'job-1', 'scan', 'pending', 'missing.raw')"
                )
            conn.rollback()
        finally:
            conn.close()

    def test_partial_unique_identity_is_enforced_across_concurrent_connections(self) -> None:
        setup = connect_database(self.db_path)
        try:
            init_schema(setup)
            self._insert_root_and_asset(setup)
            setup.execute(
                "INSERT INTO jobs(job_id, job_kind, status, phase, root_id) VALUES ('job-1', 'scan', 'queued', 'planning', 'root-1')"
            )
            setup.commit()
        finally:
            setup.close()
        start = threading.Barrier(2)
        inserted: list[str] = []
        errors: list[BaseException] = []

        def insert_item(item_id: str) -> None:
            worker = connect_database(self.db_path)
            try:
                start.wait(timeout=3)
                with transaction(worker, mode="IMMEDIATE"):
                    worker.execute(
                        "INSERT INTO job_items(item_id, job_id, stage, status, asset_id) VALUES (?, 'job-1', 'scan', 'pending', 'asset-1')",
                        (item_id,),
                    )
                inserted.append(item_id)
            except BaseException as exc:
                errors.append(exc)
            finally:
                worker.close()

        threads = [threading.Thread(target=insert_item, args=(item_id,)) for item_id in ("item-a", "item-b")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertEqual(1, len(inserted))
        self.assertEqual(1, len(errors))
        self.assertIsInstance(errors[0], sqlite3.IntegrityError)
        check = connect_database(self.db_path)
        try:
            self.assertEqual(1, check.execute("SELECT COUNT(*) AS count FROM job_items").fetchone()["count"])
        finally:
            check.close()

    def test_two_connections_serialize_and_apply_the_migration_once(self) -> None:
        conn = self._legacy_connection()
        self._insert_legacy_job(conn)
        self._insert_legacy_item(conn)
        conn.commit()
        conn.close()
        start = threading.Barrier(2)
        errors: list[BaseException] = []

        def migrate() -> None:
            worker = connect_database(self.db_path)
            try:
                start.wait(timeout=3)
                init_schema(worker)
            except BaseException as exc:
                errors.append(exc)
            finally:
                worker.close()

        threads = [threading.Thread(target=migrate), threading.Thread(target=migrate)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertEqual([], errors)
        self.assertTrue(all(not thread.is_alive() for thread in threads))
        check = connect_database(self.db_path)
        try:
            self.assertEqual(1, check.execute("SELECT COUNT(*) AS count FROM jobs").fetchone()["count"])
            self.assertEqual(1, check.execute("SELECT COUNT(*) AS count FROM job_items").fetchone()["count"])
            self.assertEqual(1, check.execute("SELECT COUNT(*) AS count FROM schema_migrations WHERE version=59001").fetchone()["count"])
        finally:
            check.close()

    def test_runner_rejects_applied_name_and_checksum_drift(self) -> None:
        conn = connect_database(self.db_path)
        try:
            init_schema(conn)

            def apply_marker(connection):
                connection.execute("CREATE TABLE migration_marker(id INTEGER PRIMARY KEY)")

            migration = NumberedMigration(990101, "stable_marker", apply_marker)
            conn.execute(
                "INSERT INTO schema_migrations(version, name, checksum) VALUES (?, ?, ?)",
                (migration.version, "renamed_marker", migration.checksum),
            )
            conn.commit()
            with self.assertRaisesRegex(RuntimeError, "name mismatch"):
                run_numbered_migrations(conn, (migration,))
            conn.execute("UPDATE schema_migrations SET name='stable_marker', checksum='changed' WHERE version=990101")
            conn.commit()
            with self.assertRaisesRegex(RuntimeError, "checksum mismatch"):
                run_numbered_migrations(conn, (migration,))
        finally:
            conn.close()

    def test_runner_normalizes_backend_package_prefix_in_migration_checksums(self) -> None:
        conn = self._legacy_connection()
        try:
            def prefixed_apply(_conn):
                raise AssertionError("an applied migration must not run again")

            prefixed_apply.__module__ = "backend.app.infrastructure.sqlite.example_migration"
            migration = NumberedMigration(990102, "package_prefix_marker", prefixed_apply)
            legacy_source = (
                f"{migration.version}:{migration.name}:"
                f"{prefixed_apply.__module__}.{prefixed_apply.__name__}"
            )
            legacy_checksum = hashlib.sha256(legacy_source.encode("utf-8")).hexdigest()
            conn.execute(
                "INSERT INTO schema_migrations(version, name, checksum) VALUES (?, ?, ?)",
                (migration.version, migration.name, legacy_checksum),
            )
            conn.commit()

            run_numbered_migrations(conn, (migration,))

            stored = conn.execute(
                "SELECT checksum FROM schema_migrations WHERE version=?",
                (migration.version,),
            ).fetchone()["checksum"]
        finally:
            conn.close()

        self.assertIn(legacy_checksum, migration.compatible_checksums)
        self.assertEqual(migration.checksum, stored)
        self.assertNotEqual(legacy_checksum, migration.checksum)

    def test_retired_migration_is_validated_without_replaying_it_on_new_databases(self) -> None:
        retired = next(item for item in RETIRED_MIGRATIONS if item.version == 53001)
        conn = connect_database(self.db_path)
        try:
            init_schema(conn)
            self.assertIsNone(
                conn.execute(
                    "SELECT 1 FROM schema_migrations WHERE version=?",
                    (retired.version,),
                ).fetchone()
            )

            prefixed_checksum = next(
                checksum for checksum in retired.compatible_checksums if checksum != retired.checksum
            )
            conn.execute(
                "INSERT INTO schema_migrations(version, name, checksum) VALUES (?, ?, ?)",
                (retired.version, retired.name, prefixed_checksum),
            )
            conn.commit()

            init_schema(conn)

            stored = conn.execute(
                "SELECT name, checksum FROM schema_migrations WHERE version=?",
                (retired.version,),
            ).fetchone()
            self.assertEqual(retired.name, stored["name"])
            self.assertEqual(retired.checksum, stored["checksum"])
        finally:
            conn.close()

    def test_retired_migration_rejects_name_and_checksum_drift(self) -> None:
        retired = next(item for item in RETIRED_MIGRATIONS if item.version == 53001)
        conn = connect_database(self.db_path)
        try:
            init_schema(conn)
            conn.execute(
                "INSERT INTO schema_migrations(version, name, checksum) VALUES (?, 'renamed', ?)",
                (retired.version, retired.checksum),
            )
            conn.commit()
            with self.assertRaisesRegex(RuntimeError, "name mismatch"):
                init_schema(conn)

            conn.execute(
                "UPDATE schema_migrations SET name=?, checksum='changed' WHERE version=?",
                (retired.name, retired.version),
            )
            conn.commit()
            with self.assertRaisesRegex(RuntimeError, "checksum mismatch"):
                init_schema(conn)
        finally:
            conn.close()

    def test_prechecksum_ledger_is_upgraded_and_validated_by_name(self) -> None:
        conn = connect_database(self.db_path)
        try:
            conn.execute(
                """
                CREATE TABLE schema_migrations(
                  version INTEGER PRIMARY KEY,
                  name TEXT NOT NULL,
                  applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                "INSERT INTO schema_migrations(version, name) VALUES (45001, 'asset_shot_date_columns')"
            )
            conn.commit()

            init_schema(conn)

            columns = {row["name"] for row in conn.execute("PRAGMA table_info(schema_migrations)").fetchall()}
            row = conn.execute("SELECT checksum, diagnostic_json FROM schema_migrations WHERE version=45001").fetchone()
            self.assertTrue({"checksum", "diagnostic_json"}.issubset(columns))
            self.assertTrue(row["checksum"])
        finally:
            conn.close()

    def test_explicit_down_then_up_round_trip_keeps_canonical_rows(self) -> None:
        conn = connect_database(self.db_path)
        try:
            init_schema(conn)
            self._insert_root_and_asset(conn)
            conn.execute(
                """
                INSERT INTO jobs(
                  job_id, job_kind, status, phase, root_id, total_items,
                  processed_items, success_items, progress_json
                )
                VALUES ('canonical-job', 'thumbnail', 'completed', 'completed', 'root-1', 1, 1, 1, '{"source":"canonical"}')
                """
            )
            conn.execute(
                "INSERT INTO job_items(item_id, job_id, stage, status, asset_id, relative_path) VALUES ('canonical-item', 'canonical-job', 'thumbnailing', 'succeeded', 'asset-1', 'a.jpg')"
            )
            conn.execute(
                "INSERT INTO job_events(event_id, job_id, event_type, next_status, actor) VALUES ('canonical-event', 'canonical-job', 'completed', 'completed', 'worker')"
            )
            conn.commit()
            before = dict(conn.execute("SELECT * FROM jobs WHERE job_id='canonical-job'").fetchone())

            result = restore_legacy_job_tables(conn)
            self.assertEqual({"jobs": 1, "items": 1, "events": 1, "skipped_jobs": 0}, result)
            self.assertIn("scan_jobs", self._tables(conn))
            self.assertIsNone(conn.execute("SELECT 1 FROM schema_migrations WHERE version=59001").fetchone())

            init_schema(conn)
            after = dict(conn.execute("SELECT * FROM jobs WHERE job_id='canonical-job'").fetchone())
            self.assertEqual(before, after)
            self.assertNotIn("scan_jobs", self._tables(conn))
            self.assertEqual(1, conn.execute("SELECT COUNT(*) AS count FROM job_items WHERE job_id='canonical-job'").fetchone()["count"])
            self.assertEqual(1, conn.execute("SELECT COUNT(*) AS count FROM job_events WHERE job_id='canonical-job'").fetchone()["count"])
        finally:
            conn.close()

    def test_down_runtime_mutations_are_merged_on_reupgrade(self) -> None:
        conn = connect_database(self.db_path)
        try:
            init_schema(conn)
            self._insert_root_and_asset(conn)
            conn.execute(
                """
                INSERT INTO jobs(
                  job_id, job_kind, status, phase, root_id, asset_id, folder_path,
                  scope_json, options_json, total_items, processed_items, success_items,
                  progress_json, retry_policy_json, error_code, severity, report_path,
                  result_path, created_at, queued_at, started_at, last_heartbeat_at
                )
                VALUES (
                  'canonical-job', 'thumbnail', 'running', 'thumbnailing', 'root-1',
                  'asset-1', 'trip', '{"scope":"canonical"}', '{"option":true}',
                  4, 1, 1, '{"source":"canonical"}', '{"max_attempts":3}',
                  'CANONICAL_ONLY', 'warning', 'report.json', 'result.json',
                  '2025-01-01 00:00:00', '2025-01-01 00:00:00',
                  '2025-01-01 00:00:01', '2025-01-01 00:00:02'
                )
                """
            )
            conn.execute(
                """
                INSERT INTO job_items(
                  item_id, job_id, stage, status, asset_id, relative_path,
                  source_json, attempt_index, total_units, processed_units,
                  bytes_total, bytes_processed, error_code, diagnostic_json,
                  created_at, started_at
                )
                VALUES (
                  'canonical-item', 'canonical-job', 'thumbnailing', 'running',
                  'asset-1', 'a.jpg', '{"source":"canonical"}', 2, 4, 1,
                  400, 100, 'ITEM_CANONICAL_ONLY', '{"source":"canonical"}',
                  '2025-01-01 00:00:00', '2025-01-01 00:00:01'
                )
                """
            )
            conn.commit()

            restore_legacy_job_tables(conn)
            conn.execute(
                """
                UPDATE scan_jobs
                SET status='completed_with_errors', scan_phase='completed',
                    total_files=5, processed_files=5, created_assets=2,
                    updated_assets=3, skipped_files=1, failed_files=1,
                    progress_json=?, error_message='one legacy failure',
                    last_heartbeat_at='2025-01-01 00:00:09',
                    finished_at='2025-01-01 00:00:10'
                WHERE job_id='canonical-job'
                """,
                (json.dumps({"legacy_run": {"worker": "old-version"}}),),
            )
            conn.execute(
                """
                UPDATE scan_job_items
                SET status='done', total_units=5, processed_units=5,
                    diagnostic_json=?, finished_at='2025-01-01 00:00:10'
                WHERE item_id='canonical-item'
                """,
                (json.dumps({"legacy_run": {"attempt": 2}}),),
            )
            conn.commit()
            down_progress = json.loads(
                conn.execute("SELECT progress_json FROM scan_jobs WHERE job_id='canonical-job'").fetchone()[
                    "progress_json"
                ]
            )
            down_diagnostic = json.loads(
                conn.execute(
                    "SELECT diagnostic_json FROM scan_job_items WHERE item_id='canonical-item'"
                ).fetchone()["diagnostic_json"]
            )
            self.assertIn("_canonical_rollback", down_progress)
            self.assertIn("_canonical_rollback", down_diagnostic)

            init_schema(conn)

            job = dict(conn.execute("SELECT * FROM jobs WHERE job_id='canonical-job'").fetchone())
            item = dict(conn.execute("SELECT * FROM job_items WHERE item_id='canonical-item'").fetchone())
            migration = json.loads(
                conn.execute("SELECT diagnostic_json FROM schema_migrations WHERE version=59001").fetchone()[
                    "diagnostic_json"
                ]
            )
        finally:
            conn.close()

        self.assertEqual("completed_with_errors", job["status"])
        self.assertEqual("completed", job["phase"])
        self.assertEqual((5, 5, 3, 1, 1), tuple(job[key] for key in (
            "total_items", "processed_items", "success_items", "failed_items", "skipped_items"
        )))
        self.assertEqual("one legacy failure", job["error_message"])
        self.assertEqual("2025-01-01 00:00:10", job["finished_at"])
        self.assertEqual("asset-1", job["asset_id"])
        self.assertEqual("trip", job["folder_path"])
        self.assertEqual('{"scope":"canonical"}', job["scope_json"])
        self.assertEqual('{"option":true}', job["options_json"])
        self.assertEqual("CANONICAL_ONLY", job["error_code"])
        self.assertEqual("report.json", job["report_path"])
        self.assertEqual("result.json", job["result_path"])
        merged_progress = json.loads(job["progress_json"])
        self.assertEqual({"worker": "old-version"}, merged_progress["legacy_run"])
        self.assertNotIn("_canonical_rollback", merged_progress)
        self.assertEqual(2, merged_progress["_legacy"]["created_assets"])
        self.assertEqual(3, merged_progress["_legacy"]["updated_assets"])

        self.assertEqual("succeeded", item["status"])
        self.assertEqual((5, 5), (item["total_units"], item["processed_units"]))
        self.assertEqual('{"source":"canonical"}', item["source_json"])
        self.assertEqual(2, item["attempt_index"])
        self.assertEqual((400, 100), (item["bytes_total"], item["bytes_processed"]))
        self.assertEqual("ITEM_CANONICAL_ONLY", item["error_code"])
        merged_diagnostic = json.loads(item["diagnostic_json"])
        self.assertEqual({"attempt": 2}, merged_diagnostic["legacy_run"])
        self.assertNotIn("_canonical_rollback", merged_diagnostic)
        self.assertEqual(1, migration["merged_rollback_jobs"])
        self.assertEqual(1, migration["merged_rollback_items"])

    def test_expired_and_blocked_event_semantics_survive_repeated_down_up_and_legacy_edits(self) -> None:
        conn = connect_database(self.db_path)
        try:
            init_schema(conn)
            self._insert_root_and_asset(conn)
            conn.executemany(
                """
                INSERT INTO jobs(job_id, job_kind, status, phase, root_id)
                VALUES (?, 'scan', ?, ?, 'root-1')
                """,
                (
                    ("expired-job", "expired", "expired"),
                    ("blocked-job", "blocked", "blocked"),
                ),
            )
            conn.executemany(
                """
                INSERT INTO job_events(
                  event_id, job_id, event_type, previous_status, next_status,
                  actor, safe_boundary, payload_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    (
                        "expired-event",
                        "expired-job",
                        "expired",
                        "running",
                        "expired",
                        "expiry-worker",
                        "expiry:final",
                        '{"reason":"ttl"}',
                    ),
                    (
                        "blocked-event",
                        "blocked-job",
                        "blocked",
                        "queued",
                        "blocked",
                        "guard",
                        "readiness",
                        '{"reason":"dependency"}',
                    ),
                ),
            )
            conn.commit()
            original_events = {
                row["event_id"]: dict(row)
                for row in conn.execute(
                    """
                    SELECT event_id, job_id, event_type, previous_status, next_status,
                           actor, safe_boundary, payload_json
                    FROM job_events
                    ORDER BY event_id
                    """
                ).fetchall()
            }

            for _cycle in range(2):
                restore_legacy_job_tables(conn)
                legacy_events = {
                    row["event_id"]: dict(row)
                    for row in conn.execute(
                        """
                        SELECT event_id, action, previous_status, next_status, diagnostic_json
                        FROM job_lifecycle_events
                        ORDER BY event_id
                        """
                    ).fetchall()
                }
                self.assertEqual("cancelled", legacy_events["expired-event"]["next_status"])
                self.assertEqual("failed", legacy_events["blocked-event"]["next_status"])
                for event_id, legacy in legacy_events.items():
                    rollback = json.loads(legacy["diagnostic_json"])["_canonical_rollback"]
                    self.assertEqual("canonical-job-runtime-rollback", rollback["_provenance"]["source"])
                    self.assertEqual("event", rollback["_provenance"]["entity"])
                    self.assertEqual(event_id, rollback["_provenance"]["entity_id"])
                    self.assertIn("_legacy_snapshot", rollback)

                init_schema(conn)
                restored = {
                    row["event_id"]: dict(row)
                    for row in conn.execute(
                        """
                        SELECT event_id, job_id, event_type, previous_status, next_status,
                               actor, safe_boundary, payload_json
                        FROM job_events
                        ORDER BY event_id
                        """
                    ).fetchall()
                }
                self.assertEqual(original_events, restored)
                statuses = {
                    row["job_id"]: row["status"]
                    for row in conn.execute(
                        "SELECT job_id, status FROM jobs WHERE job_id IN ('expired-job', 'blocked-job')"
                    ).fetchall()
                }
                self.assertEqual({"expired-job": "expired", "blocked-job": "blocked"}, statuses)

            restore_legacy_job_tables(conn)
            conn.execute(
                """
                UPDATE job_lifecycle_events
                SET action='legacy_failure', next_status='failed', diagnostic_json='{"legacy":"changed"}'
                WHERE event_id='expired-event'
                """
            )
            conn.commit()
            preserved = json.loads(
                conn.execute(
                    "SELECT diagnostic_json FROM job_lifecycle_events WHERE event_id='expired-event'"
                ).fetchone()["diagnostic_json"]
            )
            self.assertIn("_canonical_rollback", preserved)

            init_schema(conn)
            modified = dict(
                conn.execute(
                    """
                    SELECT event_type, previous_status, next_status, actor, safe_boundary, payload_json
                    FROM job_events
                    WHERE event_id='expired-event'
                    """
                ).fetchone()
            )
            diagnostic = json.loads(
                conn.execute("SELECT diagnostic_json FROM schema_migrations WHERE version=59001").fetchone()[
                    "diagnostic_json"
                ]
            )
        finally:
            conn.close()

        self.assertEqual("legacy_failure", modified["event_type"])
        self.assertEqual("running", modified["previous_status"])
        self.assertEqual("failed", modified["next_status"])
        self.assertEqual("expiry-worker", modified["actor"])
        self.assertEqual("expiry:final", modified["safe_boundary"])
        self.assertEqual({"legacy": "changed"}, json.loads(modified["payload_json"]))
        self.assertEqual(2, diagnostic["merged_rollback_events"])

    def test_rollback_skips_rootless_jobs_and_their_children_without_touching_canonical_rows(self) -> None:
        conn = connect_database(self.db_path)
        try:
            init_schema(conn)
            self._insert_root_and_asset(conn)
            conn.execute(
                """
                INSERT INTO jobs(job_id, job_kind, status, phase, root_id)
                VALUES ('rootless-job', 'scan', 'completed', 'completed', 'root-1')
                """
            )
            conn.execute(
                """
                INSERT INTO job_items(item_id, job_id, stage, status, asset_id, relative_path)
                VALUES ('rootless-item', 'rootless-job', 'scan', 'succeeded', 'asset-1', 'a.jpg')
                """
            )
            conn.execute(
                """
                INSERT INTO job_events(event_id, job_id, event_type, previous_status, next_status, actor)
                VALUES ('rootless-event', 'rootless-job', 'completed', 'running', 'completed', 'worker')
                """
            )
            conn.execute("DELETE FROM library_roots WHERE root_id='root-1'")
            conn.commit()
            before = self._canonical_rows(conn)

            result = restore_legacy_job_tables(conn)

            self.assertEqual({"jobs": 0, "items": 0, "events": 0, "skipped_jobs": 1}, result)
            self.assertEqual(0, conn.execute("SELECT COUNT(*) AS count FROM scan_jobs").fetchone()["count"])
            self.assertEqual(0, conn.execute("SELECT COUNT(*) AS count FROM scan_job_items").fetchone()["count"])
            self.assertEqual(0, conn.execute("SELECT COUNT(*) AS count FROM job_lifecycle_events").fetchone()["count"])
            self.assertEqual(before, self._canonical_rows(conn))
            self.assertTrue({59001, 59002}.isdisjoint(self._migration_versions(conn)))

            init_schema(conn)

            self.assertEqual(before, self._canonical_rows(conn))
            self.assertTrue({59001, 59002}.issubset(self._migration_versions(conn)))
            self.assertTrue({"scan_jobs", "scan_job_items", "job_lifecycle_events"}.isdisjoint(self._tables(conn)))
        finally:
            conn.close()

    def _legacy_connection(self, *, include_runtime: bool = False):
        conn = connect_database(self.db_path)
        conn.executescript(LEGACY_SCHEMA)
        if include_runtime:
            from backend.app.infrastructure.sqlite.schema_job_runtime import JOB_RUNTIME_SCHEMA

            conn.executescript(JOB_RUNTIME_SCHEMA)
        self._insert_root_and_asset(conn)
        conn.commit()
        return conn

    @staticmethod
    def _tables(conn) -> set[str]:
        return {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

    @staticmethod
    def _migration_versions(conn) -> set[int]:
        tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "schema_migrations" not in tables:
            return set()
        return {int(row["version"]) for row in conn.execute("SELECT version FROM schema_migrations").fetchall()}

    @staticmethod
    def _canonical_rows(conn) -> dict[str, list[dict]]:
        return {
            table: [dict(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()]
            for table in ("jobs", "job_items", "job_events")
        }

    @staticmethod
    def _insert_root_and_asset(conn) -> None:
        if not conn.execute("SELECT 1 FROM library_roots WHERE root_id='root-1'").fetchone():
            conn.execute(
                "INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path) VALUES ('root-1', 'Root', 'C:/Root', 'C:/Root/.archive')"
            )
        if not conn.execute("SELECT 1 FROM assets WHERE asset_id='asset-1'").fetchone():
            conn.execute(
                """
                INSERT INTO assets(
                  asset_id, root_id, relative_path, absolute_path_hash, size_bytes,
                  mtime_ns, file_format, media_type, content_signature
                )
                VALUES ('asset-1', 'root-1', 'a.jpg', 'hash', 1, 1, 'jpg', 'image', 'sig')
                """
            )

    @staticmethod
    def _insert_legacy_job(
        conn,
        *,
        status: str = "created",
        processed_files: int = 0,
        failed_files: int = 0,
        skipped_files: int = 0,
        error_message: str | None = None,
    ) -> None:
        conn.execute(
            """
            INSERT INTO scan_jobs(
              job_id, root_id, job_type, status, scan_phase, total_files,
              processed_files, created_assets, updated_assets, skipped_files,
              failed_files, progress_json, error_message, created_at,
              started_at, last_heartbeat_at, finished_at
            )
            VALUES (
              'legacy-job', 'root-1', 'scan', ?, 'discovering', 3, ?, 1, 1, ?, ?,
              '{"target_folder_path":"trip"}', ?, '2025-01-01 00:00:00',
              '2025-01-01 00:00:01', '2025-01-01 00:00:02',
              CASE WHEN ? IN ('completed','completed_with_errors','failed','cancelled') THEN '2025-01-01 00:00:03' END
            )
            """,
            (status, processed_files, skipped_files, failed_files, error_message, status),
        )

    @staticmethod
    def _insert_legacy_item(conn, *, status: str = "pending") -> None:
        conn.execute(
            """
            INSERT INTO scan_job_items(
              item_id, job_id, asset_id, relative_path, stage, status,
              total_units, processed_units, diagnostic_json, created_at
            )
            VALUES (
              'legacy-item', 'legacy-job', 'asset-1', 'a.jpg', 'scan', ?,
              10, 4, '{"phase":"scan"}', '2025-01-01 00:00:01'
            )
            """,
            (status,),
        )

    @staticmethod
    def _insert_legacy_event(conn) -> None:
        conn.execute(
            """
            INSERT INTO job_lifecycle_events(
              event_id, job_kind, job_id, action, previous_status,
              next_status, diagnostic_json, created_at
            )
            VALUES (
              'legacy-event', 'scan', 'legacy-job', 'pause_requested',
              'running', 'pausing', '{"phase":"scan"}', '2025-01-01 00:00:02'
            )
            """
        )


if __name__ == "__main__":
    unittest.main()
