from __future__ import annotations

import os

from backend.app.core.security import path_hash
from backend.app.domains.import_preflight.import_preflight_scan import directory_signature, scan_preflight_items
from backend.app.media_types import content_signature_for
from tests.scanner_fixtures import *


def group(plan, category: str):
    return next(item for item in plan["groups"] if item["category"] == category)


class ImportPreflightTest(unittest.TestCase):
    def test_jpegs_are_skipped_by_default(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "incoming"
            root.mkdir()
            write_synthetic_jpeg(root / "A001.jpg", (20, 40, 60))
            Image.new("RGB", (16, 16), (10, 20, 30)).save(root / "A002.png", format="PNG")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            plan = service.import_preflight_service().create_plan(root_path=str(root), media_types=["image"])

            self.assertEqual(1, group(plan, "new")["items"])
            self.assertEqual(1, group(plan, "skipped")["items"])
            self.assertIn("JPG", group(plan, "skipped")["samples"][0]["reason"])

    def test_changed_same_path_requires_execute_choice(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            Image.new("RGB", (16, 16), (10, 20, 30)).save(root / "A001.png", format="PNG")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"], include_jpegs=True)
            Image.new("RGB", (16, 16), (90, 80, 70)).save(root / "A001.png", format="PNG")

            plan = service.import_preflight_service().create_plan(root_path=str(root), media_types=["image"])

            self.assertEqual(1, group(plan, "changed")["items"])
            self.assertTrue(group(plan, "changed")["requires_decision"])

            class FakeJobs:
                def __init__(self) -> None:
                    self.created = None

                def ensure_no_active_root_jobs(self, root_id):
                    self.root_id = root_id

                def create_processing_job(self, root_id, *, job_type, phase):
                    self.created = (root_id, job_type, phase)
                    return {"job_id": "job-1"}

                def mark_failed(self, job_id, error):
                    raise AssertionError(error)

            class FakeImports:
                def __init__(self) -> None:
                    self.allowed = None

                def scan_root(self, root_id, **kwargs):
                    self.allowed = kwargs.get("allowed_relative_paths")
                    return {"root_id": root_id, "status": "completed"}

            jobs = FakeJobs()
            imports = FakeImports()
            result = service.import_preflight_service().execute_plan(
                plan_id=plan["plan_id"],
                plan_hash=plan["plan_hash"],
                update_changed_files=True,
                jobs=jobs,
                imports=imports,
                run_detached=lambda _name, callback: callback(),
            )

            self.assertTrue(result["queued"])
            self.assertEqual({"A001.png"}, imports.allowed)
            self.assertEqual((library_root["root_id"], "scan", "planning"), jobs.created)
            runtime_job = service.job_service().get_runtime_job(plan["plan_id"])
            self.assertEqual("import_preflight", runtime_job["job_kind"])
            self.assertEqual("completed", runtime_job["status"])

    def test_execute_failure_marks_import_preflight_runtime_job_failed(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            Image.new("RGB", (16, 16), (10, 20, 30)).save(root / "A001.png", format="PNG")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            preflight = service.import_preflight_service()
            plan = preflight.create_plan(root_path=str(root), media_types=["image"])

            class FakeJobs:
                def __init__(self) -> None:
                    self.failed = None

                def ensure_no_active_root_jobs(self, root_id):
                    self.root_id = root_id

                def create_processing_job(self, root_id, *, job_type, phase):
                    return {"job_id": "job-1"}

                def mark_failed(self, job_id, error):
                    self.failed = (job_id, str(error))

            class FailingImports:
                def scan_root(self, root_id, **kwargs):
                    raise RuntimeError("scan exploded")

            jobs = FakeJobs()
            with self.assertRaisesRegex(RuntimeError, "scan exploded"):
                preflight.execute_plan(
                    plan_id=plan["plan_id"],
                    plan_hash=plan["plan_hash"],
                    update_changed_files=False,
                    jobs=jobs,
                    imports=FailingImports(),
                    run_detached=lambda _name, callback: callback(),
                )

            self.assertEqual(("job-1", "scan exploded"), jobs.failed)
            runtime_job = service.job_service().get_runtime_job(plan["plan_id"])
            summary = service.job_service().runtime_failure_summary(plan["plan_id"])
            self.assertEqual(library_root["root_id"], runtime_job["root_id"])
            self.assertEqual("import_preflight", runtime_job["job_kind"])
            self.assertEqual("failed", runtime_job["status"])
            self.assertEqual(1, summary["total_failed_items"])

    def test_execute_setup_rolls_back_job_and_plan_when_runtime_start_fails(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            Image.new("RGB", (16, 16), (10, 20, 30)).save(root / "A001.png", format="PNG")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            service.add_root(str(root))
            preflight = service.import_preflight_service()
            plan = preflight.create_plan(root_path=str(root), media_types=["image"])
            conn = service.require_conn()
            runtime_jobs_before = conn.execute("SELECT COUNT(*) AS count FROM jobs").fetchone()["count"]

            with patch(
                "backend.app.domains.import_preflight.import_preflight_service.start_plan_runtime_job",
                side_effect=RuntimeError("runtime start failed"),
            ):
                with self.assertRaisesRegex(RuntimeError, "runtime start failed"):
                    preflight.execute_plan(
                        plan_id=plan["plan_id"],
                        plan_hash=plan["plan_hash"],
                        update_changed_files=False,
                        jobs=service.job_service(),
                        imports=service.import_service(),
                        run_detached=lambda _name, _callback: None,
                    )

            persisted_plan = conn.execute(
                "SELECT status FROM import_preflight_plans WHERE plan_id=?",
                (plan["plan_id"],),
            ).fetchone()
            self.assertEqual("pending", persisted_plan["status"])
            self.assertEqual(runtime_jobs_before, conn.execute("SELECT COUNT(*) AS count FROM jobs").fetchone()["count"])
            self.assertFalse(conn.in_transaction)

    def test_execute_rejects_mismatch_expiry_directory_changes_and_active_jobs(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            Image.new("RGB", (16, 16), (10, 20, 30)).save(root / "A001.png", format="PNG")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            preflight = service.import_preflight_service()
            plan = preflight.create_plan(root_path=str(root), media_types=["image"])

            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                preflight.execute_plan(
                    plan_id=plan["plan_id"],
                    plan_hash="bad-hash",
                    update_changed_files=False,
                    jobs=service.job_service(),
                    imports=service.import_service(),
                    run_detached=lambda _name, _callback: None,
                )

            expired = preflight.create_plan(root_path=str(root), media_types=["image"])
            service.require_conn().execute(
                "UPDATE import_preflight_plans SET expires_at='2000-01-01 00:00:00' WHERE plan_id=?",
                (expired["plan_id"],),
            )
            service.require_conn().commit()
            with self.assertRaisesRegex(ValueError, "expired"):
                preflight.execute_plan(
                    plan_id=expired["plan_id"],
                    plan_hash=expired["plan_hash"],
                    update_changed_files=False,
                    jobs=service.job_service(),
                    imports=service.import_service(),
                    run_detached=lambda _name, _callback: None,
                )

            changed = preflight.create_plan(root_path=str(root), media_types=["image"])
            (root / "later.png").write_bytes(b"changed directory")
            with self.assertRaisesRegex(ValueError, "directory changed"):
                preflight.execute_plan(
                    plan_id=changed["plan_id"],
                    plan_hash=changed["plan_hash"],
                    update_changed_files=False,
                    jobs=service.job_service(),
                    imports=service.import_service(),
                    run_detached=lambda _name, _callback: None,
                )

            active = preflight.create_plan(root_path=str(root), media_types=["image"])
            service.job_service().create_processing_job(library_root["root_id"], job_type="scan")
            with self.assertRaisesRegex(ValueError, "active"):
                preflight.execute_plan(
                    plan_id=active["plan_id"],
                    plan_hash=active["plan_hash"],
                    update_changed_files=False,
                    jobs=service.job_service(),
                    imports=service.import_service(),
                    run_detached=lambda _name, _callback: None,
                )

    def test_same_name_same_size_matching_hash_is_duplicate_without_persisting_hash(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            library = base / "library"
            incoming = base / "incoming"
            library.mkdir()
            incoming.mkdir()
            original = library / "A001.jpg"
            original.write_bytes(b"same-bytes")
            (incoming / "A001.jpg").write_bytes(original.read_bytes())

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(library))
            conn = service.require_conn()
            conn.execute(
                """
                INSERT INTO assets(
                  asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
                  file_format, media_type, content_signature
                )
                VALUES ('asset-1', ?, 'A001.jpg', ?, ?, ?, 'jpg', 'image', ?)
                """,
                (
                    library_root["root_id"],
                    path_hash(original),
                    original.stat().st_size,
                    original.stat().st_mtime_ns,
                    content_signature_for(original),
                ),
            )
            conn.commit()

            plan = service.import_preflight_service().create_plan(
                root_path=str(incoming),
                media_types=["image"],
                include_jpegs=True,
            )

            self.assertEqual(1, group(plan, "duplicate")["items"])
            self.assertEqual(0, conn.execute("SELECT COUNT(*) AS count FROM asset_metadata").fetchone()["count"])

    def test_same_name_same_size_different_hash_is_new(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            library = base / "library"
            incoming = base / "incoming"
            library.mkdir()
            incoming.mkdir()
            original = library / "A001.jpg"
            original.write_bytes(b"abcd")
            (incoming / "A001.jpg").write_bytes(b"wxyz")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(library))
            conn = service.require_conn()
            conn.execute(
                """
                INSERT INTO assets(
                  asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
                  file_format, media_type, content_signature
                )
                VALUES ('asset-1', ?, 'A001.jpg', ?, ?, ?, 'jpg', 'image', ?)
                """,
                (
                    library_root["root_id"],
                    path_hash(original),
                    original.stat().st_size,
                    original.stat().st_mtime_ns,
                    content_signature_for(original),
                ),
            )
            conn.commit()

            plan = service.import_preflight_service().create_plan(
                root_path=str(incoming),
                media_types=["image"],
                include_jpegs=True,
            )

            self.assertEqual(1, group(plan, "new")["items"])
            self.assertEqual(0, group(plan, "duplicate")["items"])

    def test_xxhash_strategy_detects_duplicate_with_different_file_name(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            library = base / "library"
            incoming = base / "incoming"
            library.mkdir()
            incoming.mkdir()
            original = library / "B001.png"
            candidate = incoming / "A001.png"
            original.write_bytes(b"same image bytes")
            candidate.write_bytes(original.read_bytes())
            os.utime(candidate, (original.stat().st_mtime + 5, original.stat().st_mtime + 5))

            items, _signature = scan_preflight_items(
                selected_path=incoming,
                target={"root_id": None, "root_path": None},
                media_types=["image"],
                include_jpegs=True,
                dedupe_strategy="xxhash64",
                existing_assets=[
                    {
                        "asset_id": "asset-1",
                        "root_id": "root-1",
                        "root_path": str(library),
                        "root_name": "Library",
                        "relative_path": original.name,
                        "absolute_path_hash": path_hash(original),
                        "size_bytes": original.stat().st_size,
                        "mtime_ns": original.stat().st_mtime_ns,
                        "media_type": "image",
                        "file_format": "png",
                        "content_signature": content_signature_for(original),
                        "file_status": "online",
                    }
                ],
            )

            self.assertEqual(1, len(items))
            self.assertEqual("duplicate", items[0]["category"])
            self.assertEqual("asset-1", items[0]["match_asset_id"])
            self.assertIn("xxHash64", items[0]["reason"])

    def test_scan_preflight_ignores_sidecars_and_system_entries(self) -> None:
        with temporary_directory() as temp_dir:
            root = Path(temp_dir) / "incoming"
            root.mkdir()
            (root / "visible.png").write_bytes(b"visible")
            (root / ".DS_Store").write_bytes(b"metadata")
            (root / "._visible.png").write_bytes(b"resource fork")
            sidecar = root / ".archivesystem"
            sidecar.mkdir()
            (sidecar / "hidden.png").write_bytes(b"hidden")
            ignored_dir = root / "__MACOSX"
            ignored_dir.mkdir()
            (ignored_dir / "hidden.png").write_bytes(b"hidden")

            items, signature = scan_preflight_items(
                selected_path=root,
                target={"root_id": None, "root_path": None},
                media_types=["image"],
                include_jpegs=True,
                dedupe_strategy="fast",
                existing_assets=[],
            )

            self.assertEqual(["visible.png"], [item["source_relative_path"] for item in items])
            self.assertEqual(directory_signature(root), signature)

    def test_scanner_allowed_relative_paths_limits_imported_assets(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "A001.jpg", (20, 40, 60))
            write_synthetic_jpeg(root / "A002.jpg", (60, 40, 20))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"], include_jpegs=True, allowed_relative_paths={"A001.jpg"})

            rows = service.require_conn().execute("SELECT relative_path FROM assets").fetchall()
            self.assertEqual(["A001.jpg"], [row["relative_path"] for row in rows])

    def test_execute_completes_without_job_when_no_importable_paths(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "A001.jpg", (20, 40, 60))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"], include_jpegs=True)
            preflight = service.import_preflight_service()
            plan = preflight.create_plan(root_path=str(root), media_types=["image"], include_jpegs=True)

            class GuardJobs:
                def ensure_no_active_root_jobs(self, root_id):
                    raise AssertionError("no active-job check should run without importable paths")

                def create_processing_job(self, root_id, *, job_type, phase):
                    raise AssertionError("no scan job should be created without importable paths")

                def mark_failed(self, job_id, error):
                    raise AssertionError(error)

            class GuardImports:
                def scan_root(self, root_id, **kwargs):
                    raise AssertionError("scanner should not run without importable paths")

            result = preflight.execute_plan(
                plan_id=plan["plan_id"],
                plan_hash=plan["plan_hash"],
                update_changed_files=False,
                jobs=GuardJobs(),
                imports=GuardImports(),
                run_detached=lambda _name, _callback: (_ for _ in ()).throw(AssertionError("detached scan should not start")),
            )

            self.assertFalse(result["queued"])
            self.assertEqual(library_root["root_id"], result["root_id"])
            self.assertIsNone(result["job_id"])
            self.assertEqual("completed", result["status"])
            self.assertEqual(0, result["imported_files"])
            self.assertEqual(1, result["skipped_files"])
            row = service.require_conn().execute("SELECT status FROM import_preflight_plans WHERE plan_id=?", (plan["plan_id"],)).fetchone()
            self.assertEqual("completed", row["status"])

    def test_plan_group_paginates_samples_without_changing_totals(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "incoming"
            root.mkdir()
            Image.new("RGB", (16, 16), (10, 20, 30)).save(root / "A001.png", format="PNG")
            Image.new("RGB", (16, 16), (20, 30, 40)).save(root / "A002.png", format="PNG")
            Image.new("RGB", (16, 16), (30, 40, 50)).save(root / "A003.png", format="PNG")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            preflight = service.import_preflight_service()
            plan = preflight.create_plan(root_path=str(root), media_types=["image"])
            page = preflight.plan_group(plan["plan_id"], "new", offset=1, limit=1)

            self.assertEqual(3, page["items"])
            self.assertEqual(["A002.png"], [item["source_relative_path"] for item in page["samples"]])
            self.assertTrue(page["will_import"])

    def test_expired_preflight_preview_returns_none_without_extraction(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "incoming"
            root.mkdir()
            (root / "A001.DNG").write_bytes(jpeg_bytes((80, 60), (20, 80, 120)))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            preflight = service.import_preflight_service()
            plan = preflight.create_plan(root_path=str(root), media_types=["image"])
            sample = group(plan, "new")["samples"][0]
            service.require_conn().execute(
                "UPDATE import_preflight_plans SET expires_at='2000-01-01 00:00:00' WHERE plan_id=?",
                (plan["plan_id"],),
            )
            service.require_conn().commit()

            with patch(
                "backend.app.domains.import_preflight.import_preflight_preview_cache.thumbnail_bytes_with_method",
                side_effect=AssertionError("expired previews should not read the source file"),
            ):
                self.assertIsNone(preflight.item_preview_file(sample["item_id"]))

    def test_raw_preflight_preview_uses_embedded_cache_and_cleans_after_execute(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "incoming"
            root.mkdir()
            raw_file = root / "A001.ARW"
            raw_file.write_bytes(b"fake raw container")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            preflight = service.import_preflight_service()
            plan = preflight.create_plan(root_path=str(root), media_types=["image"])
            sample = group(plan, "new")["samples"][0]
            preview_bytes = jpeg_bytes((24, 16), (90, 40, 20))

            with patch(
                "backend.app.domains.import_preflight.import_preflight_preview_cache.thumbnail_bytes_with_method",
                return_value=(preview_bytes, "raw_embedded_preview_exif_oriented_v5"),
            ) as extractor:
                preview = preflight.item_preview_file(sample["item_id"])

            self.assertIsNotNone(preview)
            preview_path, media_type = preview
            self.assertEqual("image/jpeg", media_type)
            self.assertTrue(preview_path.exists())
            self.assertEqual(preview_bytes, preview_path.read_bytes())
            self.assertIn("import_preflight_previews", str(preview_path))
            extractor.assert_called_once()
            self.assertFalse(extractor.call_args.kwargs["raw_full_decode_fallback"])

            with patch(
                "backend.app.domains.import_preflight.import_preflight_preview_cache.thumbnail_bytes_with_method",
                side_effect=AssertionError("cached preview should be reused"),
            ):
                cached_preview = preflight.item_preview_file(sample["item_id"])
            self.assertEqual((preview_path, "image/jpeg"), cached_preview)

            class FakeJobs:
                def ensure_no_active_root_jobs(self, root_id):
                    self.root_id = root_id

                def create_processing_job(self, root_id, *, job_type, phase):
                    return {"job_id": "job-1"}

                def mark_failed(self, job_id, error):
                    raise AssertionError(error)

            class FakeImports:
                def scan_root(self, root_id, **kwargs):
                    return {"root_id": root_id, "status": "completed"}

            result = preflight.execute_plan(
                plan_id=plan["plan_id"],
                plan_hash=plan["plan_hash"],
                update_changed_files=False,
                jobs=FakeJobs(),
                imports=FakeImports(),
                run_detached=lambda _name, callback: callback(),
            )

            self.assertTrue(result["queued"])
            self.assertFalse(preview_path.exists())

    def test_raw_preflight_preview_reads_jpeg_segment_when_extension_is_raw(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "incoming"
            root.mkdir()
            (root / "A001.DNG").write_bytes(jpeg_bytes((80, 60), (20, 80, 120)))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            plan = service.import_preflight_service().create_plan(root_path=str(root), media_types=["image"])
            sample = group(plan, "new")["samples"][0]
            preview = service.import_preflight_service().item_preview_file(sample["item_id"])

            self.assertIsNotNone(preview)
            preview_path, media_type = preview
            self.assertEqual("image/jpeg", media_type)
            self.assertTrue(preview_path.exists())
            self.assertGreater(preview_path.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
