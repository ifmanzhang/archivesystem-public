from __future__ import annotations

from tests.scanner_fixtures import *
from backend.app.domains.assets.asset_listing_query import AssetFilterQuery, AssetListQuery
from backend.app.domains.thumbnails.derivatives import PILLOW_THUMBNAIL_METHOD
from backend.app.domains.scanner.scanner_models import ThumbnailTask
from backend.app.domains.scanner.scanner_thumbnail_pipeline import build_thumbnail_results


class ScannerThumbnailTest(unittest.TestCase):
    def test_backfill_missing_thumbnails_without_reembedding(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "needs-thumb.jpg", (10, 30, 90))

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_thumbnails(library_root["root_id"])

            conn = service.require_conn()
            asset_id = conn.execute("SELECT asset_id FROM assets").fetchone()["asset_id"]
            embedding_ids_before = vector_store.point_ids("image_embeddings_v1")
            artifact = conn.execute("SELECT relative_path, artifact_path FROM derived_artifacts WHERE asset_id=?", (asset_id,)).fetchone()
            self.assertIsNotNone(artifact)
            thumb_path = derived_artifact_path(service, artifact)
            thumb_path.unlink()
            conn.execute("DELETE FROM derived_artifacts WHERE asset_id=?", (asset_id,))
            conn.commit()

            job = service.backfill_thumbnails(library_root["root_id"])

            self.assertEqual("completed", job["status"])
            self.assertEqual(1, job["updated_assets"])
            self.assertEqual(embedding_ids_before, vector_store.point_ids("image_embeddings_v1"))
            self.assertIsNotNone(service.read_thumbnail(asset_id))

    def test_thumbnail_coverage_requires_browser_decodable_jpeg(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "corrupt-thumb.jpg", (10, 30, 90))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_thumbnails(library_root["root_id"])

            conn = service.require_conn()
            asset_id = conn.execute("SELECT asset_id FROM assets").fetchone()["asset_id"]
            artifact = conn.execute("SELECT relative_path, artifact_path FROM derived_artifacts WHERE asset_id=?", (asset_id,)).fetchone()
            thumb_path = derived_artifact_path(service, artifact)
            thumb_path.write_bytes(b"not-a-jpeg")

            self.assertIsNone(service.read_thumbnail(asset_id))
            self.assertEqual(1, service.thumbnail_coverage()["generated_images"])
            verified = service.thumbnail_coverage(root_id=library_root["root_id"], verify=True)
            self.assertEqual("verified", verified["coverage_source"])
            self.assertEqual(0, verified["generated_images"])
            snapshot = conn.execute(
                "SELECT thumbnail_verified, total_count FROM coverage_snapshots WHERE root_id=?",
                (library_root["root_id"],),
            ).fetchone()
            self.assertEqual(0, snapshot["thumbnail_verified"])
            self.assertEqual(1, snapshot["total_count"])

            job = service.backfill_thumbnails(library_root["root_id"])

            self.assertEqual("completed", job["status"])
            self.assertEqual(1, service.thumbnail_coverage()["generated_images"])
            self.assertIsNotNone(service.read_thumbnail(asset_id))

    def test_legacy_thumbnail_generation_method_is_regenerated_for_orientation(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "legacy-thumb.jpg", (10, 30, 90))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_thumbnails(library_root["root_id"])

            conn = service.require_conn()
            asset_id = conn.execute("SELECT asset_id FROM assets").fetchone()["asset_id"]
            conn.execute("UPDATE derived_artifacts SET generation_method='pillow' WHERE asset_id=?", (asset_id,))
            conn.commit()

            stale_coverage = service.thumbnail_coverage(root_id=library_root["root_id"])
            self.assertEqual(0, stale_coverage["generated_images"])
            self.assertEqual(1, stale_coverage["missing_images"])
            self.assertIsNotNone(service.read_thumbnail(asset_id))

            job = service.backfill_thumbnails(library_root["root_id"])

            self.assertEqual("completed", job["status"])
            self.assertEqual(1, job["updated_assets"])
            artifact = conn.execute("SELECT generation_method FROM derived_artifacts WHERE asset_id=?", (asset_id,)).fetchone()
            self.assertEqual(PILLOW_THUMBNAIL_METHOD, artifact["generation_method"])
            self.assertIsNotNone(service.read_thumbnail(asset_id))
            refreshed_coverage = service.thumbnail_coverage(root_id=library_root["root_id"])
            self.assertEqual(1, refreshed_coverage["generated_images"])

    def test_thumbnail_coverage_and_asset_status_follow_asset_filters(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "filtered.jpg", (10, 30, 90))
            Image.new("RGB", (96, 64), (90, 30, 10)).save(root / "filtered.png", format="PNG")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_thumbnails(library_root["root_id"])

            jpg_coverage = service.thumbnail_coverage(root_id=library_root["root_id"], file_format_include=["jpg"])
            png_coverage = service.thumbnail_coverage(root_id=library_root["root_id"], file_format_include=["png"])
            assets = service.list_assets(AssetListQuery(filters=AssetFilterQuery(root_id=library_root["root_id"], file_format_include=["jpg"])))["items"]

            self.assertEqual(1, jpg_coverage["total_images"])
            self.assertEqual(1, jpg_coverage["generated_images"])
            self.assertEqual(1, png_coverage["total_images"])
            self.assertEqual(1, png_coverage["generated_images"])
            self.assertEqual("ready", assets[0]["thumbnail_status"])

    def test_thumbnail_pipeline_times_out_slow_item(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            source = base / "slow-thumb.jpg"
            write_synthetic_jpeg(source, (10, 30, 90))
            wait_calls = 0

            def slow_thumbnail(*args, **kwargs):
                time.sleep(1.0)
                return jpeg_bytes((16, 16), (10, 30, 90)), "slow-test"

            def on_wait() -> None:
                nonlocal wait_calls
                wait_calls += 1

            started = time.monotonic()
            results = list(
                build_thumbnail_results(
                    [ThumbnailTask("asset-1", source)],
                    workers=1,
                    item_timeout_seconds=0.05,
                    raw_full_decode_fallback=True,
                    thumbnail_bytes_with_method=slow_thumbnail,
                    on_wait=on_wait,
                )
            )

            self.assertLess(time.monotonic() - started, 0.5)
            self.assertEqual(1, len(results))
            self.assertIsNone(results[0].thumbnail)
            self.assertIn("timed out", results[0].error or "")
            self.assertGreater(wait_calls, 0)

    def test_thumbnail_job_can_pause_and_resume_without_global_lock(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            for index in range(6):
                write_synthetic_jpeg(root / f"pause-{index}.jpg", (10 + index, 30, 90))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])

            scanner_module = __import__("backend.app.domains.scanner.scanner", fromlist=["_build_thumbnail_results"])
            original = scanner_module._build_thumbnail_results

            def slow_thumbnail_batch(*args, **kwargs):
                time.sleep(0.25)
                return original(*args, **kwargs)

            result: dict[str, object] = {}

            def worker() -> None:
                result["job"] = service.backfill_thumbnails(library_root["root_id"])

            with patch("backend.app.domains.scanner.scanner._build_thumbnail_results", side_effect=slow_thumbnail_batch):
                thread = threading.Thread(target=worker)
                thread.start()
                job_id = None
                deadline = time.time() + 5
                while time.time() < deadline:
                    jobs = service.list_jobs()
                    thumbnail_job = next((job for job in jobs if job["job_type"] == "thumbnail"), None)
                    if thumbnail_job:
                        job_id = thumbnail_job["job_id"]
                        break
                    time.sleep(0.02)
                self.assertIsNotNone(job_id)
                paused = service.pause_job(str(job_id))
                self.assertIn(paused["status"], {"pausing", "paused"})
                deadline = time.time() + 5
                current = paused
                while time.time() < deadline:
                    current = next(job for job in service.list_jobs() if job["job_id"] == job_id)
                    if current["status"] == "paused":
                        break
                    time.sleep(0.05)
                self.assertEqual("paused", current["status"])
                resumed = service.resume_job(str(job_id))
                self.assertEqual("running", resumed["status"])
                thread.join(timeout=10)

            self.assertFalse(thread.is_alive())
            self.assertEqual("completed", result["job"]["status"])
            self.assertEqual(6, service.thumbnail_coverage(root_id=library_root["root_id"])["generated_images"])

    def test_forced_thumbnail_refresh_preserves_existing_good_thumbnail_if_regeneration_fails(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "keep-thumb.jpg", (10, 30, 90))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_thumbnails(library_root["root_id"])

            conn = service.require_conn()
            asset_id = conn.execute("SELECT asset_id FROM assets").fetchone()["asset_id"]
            before = service.read_thumbnail(asset_id)
            self.assertIsNotNone(before)

            with patch("backend.app.domains.scanner.scanner._thumbnail_bytes", return_value=None):
                job = service.backfill_thumbnails(library_root["root_id"], force=True)

            self.assertEqual("completed", job["status"])
            self.assertEqual(0, job["total_files"])
            self.assertEqual(before, service.read_thumbnail(asset_id))


if __name__ == "__main__":
    unittest.main()
