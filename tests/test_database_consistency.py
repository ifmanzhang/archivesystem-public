from __future__ import annotations

from pathlib import Path
import shutil
import unittest
from uuid import uuid4

from backend.app.domains.storage.storage_readiness import database_consistency_checks
from backend.app.infrastructure.sqlite.database import connect_database, init_schema


SANDBOX_TMP = Path(".test_tmp").resolve()


class DatabaseConsistencyChecksTest(unittest.TestCase):
    def setUp(self) -> None:
        SANDBOX_TMP.mkdir(parents=True, exist_ok=True)
        self.tmp = SANDBOX_TMP / f"database-consistency-{uuid4().hex}"
        self.tmp.mkdir()
        self.conn = connect_database(self.tmp / "archive.db")
        init_schema(self.conn)
        self.conn.execute(
            "INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path) VALUES ('root-1', 'Root', ?, ?)",
            (str(self.tmp / "media"), str(self.tmp / "sidecar")),
        )
        self.conn.commit()

    def tearDown(self) -> None:
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_reports_ok_for_terminal_job_with_terminal_items(self) -> None:
        self._insert_job("job-ok", "completed", "completed")
        self._insert_item("item-ok", "job-ok", "succeeded")
        self.conn.commit()

        report = database_consistency_checks(self.conn)

        self.assertEqual("ok", report["status"])
        self.assertEqual([], report["problems"])
        self.assertEqual(0, report["terminal_job_items"]["non_terminal_items"])

    def test_reports_running_item_under_terminal_job(self) -> None:
        self._insert_job("job-blocked", "blocked", "blocked")
        self._insert_item("item-running", "job-blocked", "running")
        self.conn.commit()

        report = database_consistency_checks(self.conn)

        self.assertEqual("error", report["status"])
        self.assertIn("terminal_job_items", report["problems"])
        self.assertEqual(1, report["terminal_job_items"]["non_terminal_items"])
        self.assertEqual(
            [{"job_status": "blocked", "item_status": "running", "count": 1}],
            report["terminal_job_items"]["by_status"],
        )
        self.assertEqual("item-running", report["terminal_job_items"]["samples"][0]["item_id"])

    def test_expired_job_and_cancelled_item_are_known_terminal_states(self) -> None:
        self._insert_job("job-expired", "expired", "expired")
        self._insert_item("item-cancelled", "job-expired", "cancelled")
        self.conn.commit()

        report = database_consistency_checks(self.conn)

        self.assertEqual("ok", report["status"])
        self.assertEqual([], report["status_values"]["unknown_values"])

    def test_checks_are_read_only(self) -> None:
        self._insert_job("job-cancelled", "cancelled", "cancelled")
        self._insert_item("item-running", "job-cancelled", "running")
        self.conn.commit()
        changes_before = self.conn.total_changes

        database_consistency_checks(self.conn)

        self.assertEqual(changes_before, self.conn.total_changes)
        item = self.conn.execute("SELECT status FROM job_items WHERE item_id='item-running'").fetchone()
        self.assertEqual("running", item["status"])

    def test_reports_root_path_case_duplicates(self) -> None:
        self.conn.execute(
            "INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path) VALUES ('root-2', 'Root 2', ?, ?)",
            (str(self.tmp / "MEDIA"), str(self.tmp / "sidecar-2")),
        )
        self.conn.commit()

        report = database_consistency_checks(self.conn)

        self.assertEqual("error", report["status"])
        self.assertIn("path_case_duplicates", report["problems"])
        self.assertEqual(1, len(report["path_case"]["root_path_duplicates"]))

    def test_reports_asset_relative_path_case_duplicates(self) -> None:
        self.conn.execute(
            """
            INSERT INTO assets(
              asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
              file_format, media_type, content_signature
            )
            VALUES ('asset-a', 'root-1', 'Photo.JPG', 'hash-a', 1, 1, 'jpg', 'image', 'sig-a')
            """
        )
        self.conn.execute(
            """
            INSERT INTO assets(
              asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
              file_format, media_type, content_signature
            )
            VALUES ('asset-b', 'root-1', 'photo.jpg', 'hash-b', 1, 1, 'jpg', 'image', 'sig-b')
            """
        )
        self.conn.commit()

        report = database_consistency_checks(self.conn)

        self.assertEqual("error", report["status"])
        self.assertIn("path_case_duplicates", report["problems"])
        self.assertEqual(1, len(report["path_case"]["asset_relative_path_duplicates"]))

    def test_reports_invalid_json_fields(self) -> None:
        self._insert_job("job-json", "completed", "completed")
        self.conn.execute("UPDATE jobs SET progress_json='not-json' WHERE job_id='job-json'")
        self.conn.commit()

        report = database_consistency_checks(self.conn)

        self.assertEqual("error", report["status"])
        self.assertIn("invalid_json", report["problems"])
        self.assertEqual(
            [{"table": "jobs", "column": "progress_json", "invalid_count": 1}],
            report["json_validity"]["invalid_fields"],
        )

    def test_reports_identityless_job_items_if_database_guards_were_bypassed(self) -> None:
        self._insert_job("job-identity", "running", "processing")
        self.conn.execute("DROP TRIGGER trg_job_items_require_identity_insert")
        self.conn.execute(
            "INSERT INTO job_items(item_id, job_id, stage, status) VALUES ('item-identityless', 'job-identity', 'scan', 'pending')"
        )
        self.conn.commit()

        report = database_consistency_checks(self.conn)

        self.assertEqual("error", report["status"])
        self.assertIn("job_item_identities", report["problems"])
        self.assertEqual(1, report["job_item_identities"]["missing_identities"])
        self.assertEqual("item-identityless", report["job_item_identities"]["samples"][0]["item_id"])

    def test_reports_duplicate_job_item_identities_and_missing_guards(self) -> None:
        self._insert_job("job-duplicates", "running", "processing")
        self.conn.execute(
            """
            INSERT INTO assets(
              asset_id, root_id, relative_path, absolute_path_hash, size_bytes,
              mtime_ns, file_format, media_type, content_signature
            )
            VALUES ('asset-duplicate', 'root-1', 'asset.jpg', 'hash-asset', 1, 1, 'jpg', 'image', 'sig-asset')
            """
        )
        self.conn.execute("DROP INDEX uidx_job_items_identity_asset")
        self.conn.execute("DROP INDEX uidx_job_items_identity_path")
        self.conn.executemany(
            """
            INSERT INTO job_items(item_id, job_id, stage, status, asset_id, relative_path)
            VALUES (?, 'job-duplicates', 'scan', 'succeeded', ?, ?)
            """,
            [
                ("path-1", None, "same-path.jpg"),
                ("path-2", None, "same-path.jpg"),
                ("asset-1", "asset-duplicate", "first-asset-path.jpg"),
                ("asset-2", "asset-duplicate", "second-asset-path.jpg"),
            ],
        )
        self.conn.commit()

        report = database_consistency_checks(self.conn)

        self.assertEqual("error", report["status"])
        self.assertIn("job_item_identities", report["problems"])
        identities = report["job_item_identities"]
        self.assertEqual(1, identities["duplicate_asset_identities"])
        self.assertEqual(1, identities["duplicate_path_identities"])
        self.assertEqual(
            ["uidx_job_items_identity_asset", "uidx_job_items_identity_path"],
            identities["missing_guards"],
        )

    def test_reports_terminal_job_count_invariant_violations(self) -> None:
        self._insert_job("job-bad-counts", "completed", "completed")
        self.conn.execute(
            """
            UPDATE jobs
            SET total_items=3,
                processed_items=3,
                success_items=0,
                failed_items=3,
                skipped_items=3
            WHERE job_id='job-bad-counts'
            """
        )
        self.conn.commit()

        report = database_consistency_checks(self.conn)

        self.assertEqual("error", report["status"])
        self.assertIn("job_count_invariants", report["problems"])
        self.assertEqual(1, report["job_counts"]["invalid_jobs"])
        self.assertEqual("job-bad-counts", report["job_counts"]["samples"][0]["job_id"])

    def test_reports_unknown_job_item_status(self) -> None:
        self._insert_job("job-running", "running", "processing")
        self.conn.execute(
            """
            INSERT INTO job_items(item_id, job_id, stage, status, relative_path)
            VALUES ('item-mystery', 'job-running', 'thumbnailing', 'mystery', 'photo.jpg')
            """
        )
        self.conn.commit()

        report = database_consistency_checks(self.conn)

        self.assertEqual("error", report["status"])
        self.assertIn("unknown_status_values", report["problems"])
        self.assertEqual(
            [{"table": "job_items", "column": "status", "value": "mystery", "count": 1}],
            report["status_values"]["unknown_values"],
        )

    def _insert_job(self, job_id: str, status: str, phase: str) -> None:
        self.conn.execute(
            """
            INSERT INTO jobs(job_id, root_id, job_kind, status, phase, created_at, finished_at)
            VALUES (?, 'root-1', 'thumbnail', ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """,
            (job_id, status, phase),
        )

    def _insert_item(self, item_id: str, job_id: str, status: str) -> None:
        self.conn.execute(
            """
            INSERT INTO job_items(item_id, job_id, stage, status, relative_path)
            VALUES (?, ?, 'thumbnailing', ?, 'photo.jpg')
            """,
            (item_id, job_id, status),
        )


if __name__ == "__main__":
    unittest.main()
