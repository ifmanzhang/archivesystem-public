from __future__ import annotations

from tests.scanner_fixtures import *
from backend.app.domains.assets.asset_listing_query import AssetFilterQuery, AssetListQuery
from backend.app.domains.jobs.job_queue_service import queue_scan_job
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.domains.scanner import scanner_scan_pipeline


class ScannerJobProgressTest(unittest.TestCase):
    def test_scan_cancel_flushes_buffered_terminal_item_before_settlement(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "first.jpg", (20, 40, 60))
            write_synthetic_jpeg(root / "second.jpg", (80, 100, 120))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            queued = service.create_scan_job(library_root["root_id"])
            original_update_job = scanner_scan_pipeline.update_job
            cancel_requested = False

            def update_then_cancel(conn, job_id, stats, **kwargs) -> None:
                nonlocal cancel_requested
                original_update_job(conn, job_id, stats, **kwargs)
                if not cancel_requested and stats.processed_files >= 1:
                    cancel_requested = True
                    service.cancel_job(job_id)

            with patch.object(scanner_scan_pipeline, "update_job", side_effect=update_then_cancel):
                result = service.scan_root(
                    library_root["root_id"],
                    job_id=queued["job_id"],
                    extract_metadata=False,
                )

            conn = service.require_conn()
            runtime = JobRuntimeService(conn)
            job = runtime.get_job(queued["job_id"])
            items = runtime.list_items(queued["job_id"])

            self.assertEqual("cancelled", result["status"])
            self.assertEqual("cancelled", job["status"])
            self.assertEqual(["succeeded"], [item["status"] for item in items])
            self.assertEqual(1, job["total_items"])
            self.assertEqual(1, job["processed_items"])
            self.assertEqual(1, job["success_items"])
            self.assertEqual(0, job["failed_items"])
            self.assertEqual(0, job["skipped_items"])

    def test_queued_scan_indexes_only_until_metadata_button_runs(self) -> None:
        class Payload:
            root_id = "root-1"
            include_jpegs = True

        class FakeJobs:
            def create_processing_job(self, root_id: str, job_type: str, phase: str = "planning", **kwargs):
                self.created = (root_id, job_type, phase)
                return {"job_id": "scan-job"}

        class FakeImports:
            def __init__(self) -> None:
                self.scan_kwargs = None
                self.metadata_calls = 0

            def scan_root(self, root_id: str, **kwargs):
                self.scan_kwargs = kwargs
                return {"root_id": root_id, "status": "completed"}

            def backfill_metadata(self, *args, **kwargs) -> None:
                self.metadata_calls += 1

        jobs = FakeJobs()
        imports = FakeImports()

        result = queue_scan_job(Payload(), jobs, imports, lambda _name, callback: callback())

        self.assertEqual({"queued": True, "root_id": "root-1", "job_id": "scan-job"}, result)
        self.assertEqual(("root-1", "scan", "planning"), jobs.created)
        self.assertEqual(False, imports.scan_kwargs["extract_metadata"])
        self.assertEqual(0, imports.metadata_calls)

    def test_asset_listing_supports_safe_user_selected_sorting(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "B002.jpg", (20, 40, 60))
            write_synthetic_jpeg(root / "A001.jpg", (80, 100, 120))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_thumbnails(library_root["root_id"])

            conn = service.require_conn()
            conn.execute(
                "UPDATE assets SET shot_at=?, size_bytes=?, file_format=? WHERE relative_path=?",
                ("2026-01-02 10:00:00", 200, "jpg", "B002.jpg"),
            )
            conn.execute(
                "UPDATE assets SET shot_at=?, size_bytes=?, file_format=? WHERE relative_path=?",
                ("2026-01-01 10:00:00", 100, "arw", "A001.jpg"),
            )
            conn.commit()

            by_name = service.list_assets(AssetListQuery(sort_by="filename", sort_dir="asc"))["items"]
            self.assertEqual(["A001.jpg", "B002.jpg"], [item["relative_path"] for item in by_name])

            by_shot = service.list_assets(AssetListQuery(sort_by="shot_at", sort_dir="desc"))["items"]
            self.assertEqual(["B002.jpg", "A001.jpg"], [item["relative_path"] for item in by_shot])

            by_size = service.list_assets(AssetListQuery(sort_by="file_size", sort_dir="asc"))["items"]
            self.assertEqual(["A001.jpg", "B002.jpg"], [item["relative_path"] for item in by_size])

    def test_precreated_scan_job_is_reused_for_import_progress(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "visible.jpg", (20, 40, 60))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            queued = service.create_scan_job(library_root["root_id"])
            result = service.scan_root(library_root["root_id"], job_id=queued["job_id"])

            self.assertEqual(queued["job_id"], result["job_id"])
            jobs = service.require_conn().execute("SELECT job_id, status FROM jobs").fetchall()
            self.assertEqual([(queued["job_id"], "completed")], [(row["job_id"], row["status"]) for row in jobs])

    def test_list_assets_cursor_pagination_matches_page_order(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            for index in range(5):
                write_synthetic_jpeg(root / f"image_{index}.jpg", (20 + index, 40, 60))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])

            filters = AssetFilterQuery(root_id=library_root["root_id"])
            first = service.list_assets(AssetListQuery(filters=filters, sort_by="filename", sort_dir="asc", page_size=2))
            second = service.list_assets(AssetListQuery(filters=filters, sort_by="filename", sort_dir="asc", page_size=2, cursor=first["next_cursor"]))
            third = service.list_assets(AssetListQuery(filters=filters, sort_by="filename", sort_dir="asc", page_size=2, cursor=second["next_cursor"]))
            names = [item["relative_path"] for page in (first, second, third) for item in page["items"]]
            self.assertEqual([f"image_{index}.jpg" for index in range(5)], names)
            self.assertEqual(5, first["total"])

    def test_precreated_generation_jobs_are_reused_for_immediate_progress(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "visible.jpg", (20, 40, 60))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])

            thumb_job = service.create_processing_job(library_root["root_id"], job_type="thumbnail")
            thumb_result = service.backfill_thumbnails(library_root["root_id"], job_id=thumb_job["job_id"])
            self.assertEqual(thumb_job["job_id"], thumb_result["job_id"])

            embed_job = service.create_processing_job(library_root["root_id"], job_type="embedding")
            embed_result = service.backfill_embeddings(library_root["root_id"], job_id=embed_job["job_id"])
            self.assertEqual(embed_job["job_id"], embed_result["job_id"])

            jobs = service.require_conn().execute("SELECT job_id, job_kind FROM jobs ORDER BY created_at, job_id").fetchall()
            self.assertEqual(["embedding", "scan", "thumbnail"], sorted(row["job_kind"] for row in jobs))

    def test_fast_scan_defers_metadata_to_reusable_job(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "metadata-later.jpg", (20, 40, 60))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            with patch("backend.app.domains.scanner.scanner.extract_metadata", return_value=({"camera_make": "SONY"}, None)) as metadata_mock:
                scan_job = service.create_scan_job(library_root["root_id"])
                service.scan_root(library_root["root_id"], job_id=scan_job["job_id"], extract_metadata=False)
                metadata_mock.assert_not_called()

                asset = service.require_conn().execute("SELECT camera_make, scan_status FROM assets").fetchone()
                self.assertIsNone(asset["camera_make"])
                self.assertEqual("metadata_pending", asset["scan_status"])

                metadata_job = service.create_processing_job(library_root["root_id"], job_type="metadata", phase="metadata_extracting")
                result = service.backfill_metadata(library_root["root_id"], job_id=metadata_job["job_id"])
                self.assertEqual(metadata_job["job_id"], result["job_id"])
                metadata_mock.assert_called_once()

                asset = service.require_conn().execute("SELECT camera_make, scan_status FROM assets").fetchone()
                self.assertEqual("SONY", asset["camera_make"])
                self.assertEqual("indexed", asset["scan_status"])


if __name__ == "__main__":
    unittest.main()
