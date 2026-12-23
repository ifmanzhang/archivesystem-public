from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from backend.app.core.ids import new_id
from backend.app.core.sevenzip import resolve_7zip_status, sevenzip_archive_command
from backend.app.infrastructure.sqlite.database import connect_database
from backend.app.infrastructure.vector_store import InMemoryVectorStore
from tests.scanner_fixtures import make_archive_service, make_settings, temporary_directory, write_synthetic_jpeg


def available_7zip(path: Path) -> dict:
    return {"available": True, "path": str(path), "source": "project", "version": "7-Zip test", "error": None}


class ArchivePackageTest(unittest.TestCase):
    def test_7zip_status_reports_available_and_missing(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            tool = base / "tools" / "7z.exe"
            tool.parent.mkdir(parents=True, exist_ok=True)
            tool.write_text("", encoding="utf-8")
            completed = subprocess.CompletedProcess([str(tool), "i"], 0, stdout="7-Zip 24.09\n", stderr="")
            with patch("backend.app.core.sevenzip.subprocess.run", return_value=completed):
                status = resolve_7zip_status(configured_path=tool)
            self.assertTrue(status["available"])
            self.assertEqual(str(tool), status["path"])
            self.assertEqual("env", status["source"])
            self.assertIn("7-Zip", status["version"])

            missing = resolve_7zip_status(configured_path=base / "missing" / "7z.exe")
            self.assertFalse(missing["available"])
            self.assertEqual("7zip executable does not exist", missing["error"])

    def test_7zip_encryption_command_uses_password_and_header_encryption(self) -> None:
        command = sevenzip_archive_command(
            executable="7z.exe",
            archive_path="archive.7z",
            encrypted=True,
            password="secret",
        )
        self.assertIn("-psecret", command)
        self.assertIn("-mhe=on", command)

    def test_plan_and_execute_package_include_db_derived_vectors_and_report(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            tool = base / "tools" / "7z.exe"
            settings = replace(make_settings(base / "app_data"), sevenzip_path=tool)
            vector_store = InMemoryVectorStore()
            service = make_archive_service(settings, vector_store)
            service.unlock()
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "photo.jpg", (20, 40, 60))
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"], include_jpegs=True)
            service.backfill_thumbnails(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])
            conn = service.require_conn()
            asset = conn.execute("SELECT * FROM assets LIMIT 1").fetchone()
            adjusted = settings.derived_dir / "adjusted_previews" / f"asset_{asset['asset_id']}.jpg"
            adjusted.parent.mkdir(parents=True, exist_ok=True)
            adjusted.write_bytes(b"adjusted")
            conn.execute(
                """
                INSERT INTO derived_artifacts(
                  artifact_id, asset_id, artifact_type, relative_path, artifact_path,
                  source_content_signature, cache_version, export_policy, size_bytes
                )
                VALUES (?, ?, 'adjusted_full_preview', ?, ?, ?, 'test-adjusted', 'rebuildable', ?)
                """,
                (
                    new_id(),
                    asset["asset_id"],
                    adjusted.relative_to(settings.derived_dir).as_posix(),
                    adjusted.relative_to(settings.derived_dir).as_posix(),
                    asset["content_signature"],
                    adjusted.stat().st_size,
                ),
            )
            conn.commit()

            with patch("backend.app.domains.storage.archive_packages.resolve_7zip_status", return_value=available_7zip(tool)):
                plan = service.create_archive_package_plan()

            self.assertTrue(plan["can_execute"])
            self.assertEqual("none", plan["encryption_mode"])
            self.assertTrue(any(item["category"] == "derived" and item["files"] >= 2 for item in plan["contents"]))
            self.assertTrue(any(item["category"] == "vectors" and item.get("points") == 1 for item in plan["contents"]))
            payload = json.loads(conn.execute("SELECT payload_json FROM archive_package_plans WHERE plan_id=?", (plan["plan_id"],)).fetchone()["payload_json"])
            self.assertNotIn("artifacts", payload)
            self.assertIn("signature", payload)

            def fake_run(command, **kwargs):
                archive_path = Path(command[-2])
                archive_path.parent.mkdir(parents=True, exist_ok=True)
                archive_path.write_bytes(b"fake-7z")
                return subprocess.CompletedProcess(command, 0, stdout="created", stderr="")

            with patch("backend.app.domains.storage.archive_packages.resolve_7zip_status", return_value=available_7zip(tool)):
                with patch("backend.app.domains.storage.archive_packages.subprocess.run", side_effect=fake_run):
                    result = service.execute_archive_package_plan(plan["plan_id"], plan["plan_hash"])

            self.assertEqual("completed", result["status"])
            self.assertTrue(Path(result["package_path"]).exists())
            report = json.loads(Path(result["report_path"]).read_text(encoding="utf-8"))
            manifest = report["manifest"]
            self.assertFalse(manifest["encrypted"])
            self.assertTrue(any(item["path"].startswith("database/archive.db") for item in manifest["files"]))
            self.assertTrue(any("adjusted_previews" in item["path"] for item in manifest["files"]))
            self.assertTrue(any(item["path"].startswith("vectors/") for item in manifest["files"]))
            self.assertFalse((settings.temp_dir / "archive_exports" / plan["plan_id"]).exists())

    def test_missing_7zip_blocks_execution(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            missing = {"available": False, "path": None, "source": "missing", "version": None, "error": "missing"}
            with patch("backend.app.domains.storage.archive_packages.resolve_7zip_status", return_value=missing):
                plan = service.create_archive_package_plan()
            self.assertFalse(plan["can_execute"])
            self.assertIn("7zip is not available", plan["errors"])
            with self.assertRaisesRegex(ValueError, "not executable"):
                service.execute_archive_package_plan(plan["plan_id"], plan["plan_hash"])

    def test_execute_rejects_hash_mismatch_and_active_jobs(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            tool = base / "tools" / "7z.exe"
            settings = replace(make_settings(base / "app_data"), sevenzip_path=tool)
            service = make_archive_service(settings, InMemoryVectorStore())
            service.unlock()
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "photo.jpg", (20, 40, 60))
            library_root = service.add_root(str(root))
            with patch("backend.app.domains.storage.archive_packages.resolve_7zip_status", return_value=available_7zip(tool)):
                plan = service.create_archive_package_plan()

            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                service.execute_archive_package_plan(plan["plan_id"], "bad-hash")

            service.job_service().create_processing_job(library_root["root_id"], job_type="scan")
            with self.assertRaisesRegex(ValueError, "active jobs"):
                service.execute_archive_package_plan(plan["plan_id"], plan["plan_hash"])

    def test_execute_rejects_changed_package_signature(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            tool = base / "tools" / "7z.exe"
            settings = replace(make_settings(base / "app_data"), sevenzip_path=tool)
            service = make_archive_service(settings, InMemoryVectorStore())
            service.unlock()
            conn = service.require_conn()
            with patch("backend.app.domains.storage.archive_packages.resolve_7zip_status", return_value=available_7zip(tool)):
                plan = service.create_archive_package_plan()

            conn.execute("CREATE TABLE package_signature_probe(id TEXT)")
            conn.commit()

            with self.assertRaisesRegex(ValueError, "plan changed"):
                service.execute_archive_package_plan(plan["plan_id"], plan["plan_hash"])

    def test_7zip_failure_marks_plan_failed_and_removes_staging(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            tool = base / "tools" / "7z.exe"
            settings = replace(make_settings(base / "app_data"), sevenzip_path=tool)
            service = make_archive_service(settings, InMemoryVectorStore())
            service.unlock()
            conn = service.require_conn()
            with patch("backend.app.domains.storage.archive_packages.resolve_7zip_status", return_value=available_7zip(tool)):
                plan = service.create_archive_package_plan()

            def fake_run(command, **kwargs):
                Path(kwargs["cwd"], "marker.txt").write_text("staged", encoding="utf-8")
                return subprocess.CompletedProcess(command, 2, stdout="", stderr="boom")

            with patch("backend.app.domains.storage.archive_packages.resolve_7zip_status", return_value=available_7zip(tool)):
                with patch("backend.app.domains.storage.archive_packages.subprocess.run", side_effect=fake_run):
                    with self.assertRaisesRegex(RuntimeError, "boom"):
                        service.execute_archive_package_plan(plan["plan_id"], plan["plan_hash"])

            row = conn.execute(
                "SELECT status, error_message FROM archive_package_plans WHERE plan_id=?",
                (plan["plan_id"],),
            ).fetchone()
            self.assertEqual("failed", row["status"])
            self.assertIn("boom", row["error_message"])
            runtime_job = service.job_service().get_runtime_job(plan["plan_id"])
            summary = service.job_service().runtime_failure_summary(plan["plan_id"])
            self.assertEqual("archive_package", runtime_job["job_kind"])
            self.assertEqual("failed", runtime_job["status"])
            self.assertEqual(1, summary["total_failed_items"])
            self.assertFalse((settings.temp_dir / "archive_exports" / plan["plan_id"]).exists())
            self.assertFalse(conn.in_transaction)
            persisted = connect_database(settings.db_path)
            try:
                persisted_plan = persisted.execute(
                    "SELECT status, error_message FROM archive_package_plans WHERE plan_id=?",
                    (plan["plan_id"],),
                ).fetchone()
                persisted_runtime = persisted.execute(
                    "SELECT status FROM jobs WHERE job_id=?",
                    (plan["plan_id"],),
                ).fetchone()
            finally:
                persisted.close()
            self.assertEqual("failed", persisted_plan["status"])
            self.assertIn("boom", persisted_plan["error_message"])
            self.assertEqual("failed", persisted_runtime["status"])

    def test_restore_preflight_reads_manifest_and_flags_encrypted_without_key(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            tool = base / "tools" / "7z.exe"
            settings = replace(make_settings(base / "app_data"), sevenzip_path=tool)
            service = make_archive_service(settings, InMemoryVectorStore())
            service.unlock()
            package = base / "archive.7z"
            package.write_bytes(b"fake")
            manifest = {
                "manifest_version": 1,
                "package_name": "archive.7z",
                "encrypted": True,
                "encryption_mode": "7z-header",
                "contents": [],
                "files": [],
            }
            completed = subprocess.CompletedProcess(["7z"], 0, stdout=json.dumps(manifest), stderr="")
            with patch("backend.app.domains.storage.archive_packages.resolve_7zip_status", return_value=available_7zip(tool)):
                with patch("backend.app.domains.storage.archive_packages.subprocess.run", return_value=completed):
                    result = service.archive_package_restore_preflight(str(package))
            self.assertEqual("error", result["status"])
            self.assertTrue(result["encrypted"])
            self.assertIn("no application key", result["errors"][0])


if __name__ == "__main__":
    unittest.main()
