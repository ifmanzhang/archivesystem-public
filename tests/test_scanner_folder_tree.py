from __future__ import annotations

from tests.scanner_fixtures import *
from backend.app.domains.assets.asset_listing_query import AssetFilterQuery, AssetListQuery
from backend.app.domains.jobs.runtime import JobRuntimeService


class ScannerFolderTreeTest(unittest.TestCase):
    def test_scanner_skips_sidecar_directory(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "visible.jpg", (1, 2, 3))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            sidecar = root / ".archivesystem"
            sidecar.mkdir()
            write_synthetic_jpeg(sidecar / "hidden.jpg", (4, 5, 6))
            service.scan_root(library_root["root_id"])

            conn = service.require_conn()
            assets = conn.execute("SELECT relative_path FROM assets").fetchall()
            self.assertEqual(["visible.jpg"], [row["relative_path"] for row in assets])

    def test_scanner_skips_macos_appledouble_files(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "visible.jpg", (1, 2, 3))
            (root / "._visible.jpg").write_bytes(b"APPLEDOUBLE")
            (root / "._MG_0001.CR2").write_bytes(b"APPLEDOUBLE")
            macosx = root / "__MACOSX"
            macosx.mkdir()
            write_synthetic_jpeg(macosx / "hidden.jpg", (4, 5, 6))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_thumbnails(library_root["root_id"])

            conn = service.require_conn()
            assets = conn.execute("SELECT relative_path FROM assets ORDER BY relative_path").fetchall()
            self.assertEqual(["visible.jpg"], [row["relative_path"] for row in assets])
            job = conn.execute("SELECT * FROM jobs WHERE job_kind='thumbnail' ORDER BY created_at DESC LIMIT 1").fetchone()
            self.assertEqual(1, job["total_items"])
            self.assertEqual(0, job["failed_items"])

    def test_scan_root_can_skip_jpeg_imports(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "skip.jpg", (1, 2, 3))
            Image.new("RGB", (32, 32), (4, 5, 6)).save(root / "keep.png", format="PNG")
            (root / "notes.txt").write_text("not media", encoding="utf-8")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            job = service.scan_root(library_root["root_id"], include_jpegs=False)

            conn = service.require_conn()
            assets = conn.execute("SELECT relative_path FROM assets ORDER BY relative_path").fetchall()
            self.assertEqual(["keep.png"], [row["relative_path"] for row in assets])
            runtime_job = JobRuntimeService(conn).get_job(job["job_id"])
            self.assertEqual(3, runtime_job["total_items"])
            self.assertEqual(3, runtime_job["processed_items"])
            self.assertEqual(1, runtime_job["success_items"])
            self.assertEqual(2, runtime_job["skipped_items"])
            self.assertEqual(
                ["skipped", "skipped", "succeeded"],
                sorted(row["status"] for row in JobRuntimeService(conn).list_items(job["job_id"])),
            )

    def test_directory_browser_lists_windows_directories_and_hides_sidecar(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            (root / "shoot-a").mkdir(parents=True)

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()

            listing = service.list_directories(str(root))
            self.assertEqual(str(root.resolve()), listing["path"])
            self.assertEqual([{"name": "shoot-a", "path": str((root / "shoot-a").resolve())}], listing["directories"])

            with self.assertRaises(ValueError):
                service.list_directories(str(root / ".archivesystem"))

    def test_remove_root_can_hide_or_purge_generated_data(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "remove.jpg", (20, 40, 60))

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_thumbnails(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])

            self.assertEqual(1, service.list_assets(AssetListQuery(page_size=10))["total"])
            self.assertEqual(1, len(vector_store.point_ids("image_embeddings_v1")))

            service.remove_root(library_root["root_id"], purge_generated=False)
            self.assertEqual([], service.list_roots())
            self.assertEqual(0, service.list_assets(AssetListQuery(page_size=10))["total"])
            self.assertEqual(1, len(vector_store.point_ids("image_embeddings_v1")))

            restored = service.add_root(str(root))
            self.assertEqual(library_root["root_id"], restored["root_id"])
            self.assertEqual(1, service.list_assets(AssetListQuery(page_size=10))["total"])

            service.remove_root(library_root["root_id"], purge_generated=False)
            restored_case_variant = service.add_root(str(root).upper())
            self.assertEqual(library_root["root_id"], restored_case_variant["root_id"])
            self.assertEqual("active", restored_case_variant["status"])

            conn = service.require_conn()
            artifact = conn.execute("SELECT relative_path, artifact_path FROM derived_artifacts").fetchone()
            artifact_path = derived_artifact_path(service, artifact)
            self.assertTrue(artifact_path.exists())

            result = service.remove_root(library_root["root_id"], purge_generated=True)
            self.assertTrue(result["purged"])
            self.assertEqual(0, conn.execute("SELECT COUNT(*) AS count FROM assets").fetchone()["count"])
            self.assertEqual(0, len(vector_store.point_ids("image_embeddings_v1")))
            self.assertFalse(artifact_path.exists())

    def test_root_tree_and_folder_filter_include_subdirectories(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            nested = root / "ProjectA" / "Day1"
            nested.mkdir(parents=True)
            write_synthetic_jpeg(root / "top.jpg", (20, 40, 60))
            write_synthetic_jpeg(nested / "nested.jpg", (60, 40, 20))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])

            tree = service.list_root_tree()[0]
            self.assertEqual(2, tree["asset_count"])
            self.assertEqual("ProjectA", tree["tree"]["children"][0]["name"])
            self.assertEqual("ProjectA/Day1", tree["tree"]["children"][0]["children"][0]["path"])
            folder_rows = (
                service.require_conn()
                .execute(
                    "SELECT folder_path, asset_count FROM asset_folders WHERE root_id=? ORDER BY folder_path",
                    (library_root["root_id"],),
                )
                .fetchall()
            )
            self.assertEqual([("", 2), ("ProjectA", 1), ("ProjectA/Day1", 1)], [(row["folder_path"], row["asset_count"]) for row in folder_rows])

            filtered = service.list_assets(
                AssetListQuery(
                    filters=AssetFilterQuery(root_id=library_root["root_id"], folder_path="ProjectA/Day1"),
                    page_size=10,
                )
            )
            self.assertEqual(["ProjectA/Day1/nested.jpg"], [item["relative_path"] for item in filtered["items"]])

    def test_root_tree_media_counts_use_folder_index(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            image_dir = root / "ProjectA" / "Images"
            video_dir = root / "ProjectA" / "Videos"
            image_dir.mkdir(parents=True)
            video_dir.mkdir(parents=True)
            write_synthetic_jpeg(image_dir / "still.jpg", (20, 40, 60))
            (video_dir / "clip.mp4").write_bytes(b"not-a-real-video")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])

            image_tree = service.list_root_tree(["image"])[0]["tree"]
            video_tree = service.list_root_tree(["video"])[0]["tree"]

            self.assertEqual(1, image_tree["asset_count"])
            self.assertEqual(1, video_tree["asset_count"])
            self.assertEqual("ProjectA", image_tree["children"][0]["name"])
            self.assertEqual("ProjectA", video_tree["children"][0]["name"])
            self.assertEqual("Images", image_tree["children"][0]["children"][0]["name"])
            self.assertEqual("Videos", video_tree["children"][0]["children"][0]["name"])

            folder_rows = (
                service.require_conn()
                .execute(
                    "SELECT folder_path, asset_count, image_count, video_count FROM asset_folders WHERE root_id=? ORDER BY folder_path",
                    (library_root["root_id"],),
                )
                .fetchall()
            )
            self.assertIn(("", 2, 1, 1), [(row["folder_path"], row["asset_count"], row["image_count"], row["video_count"]) for row in folder_rows])

            image_facets = service.metadata_facets(root_id=library_root["root_id"], media_types=["image"])
            video_facets = service.metadata_facets(root_id=library_root["root_id"], media_types=["video"])
            self.assertEqual([{"value": "jpg", "count": 1}], image_facets["file_formats"])
            self.assertEqual([{"value": "mp4", "count": 1}], video_facets["file_formats"])

    def test_folder_index_rebuild_is_idempotent_with_existing_rows(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir(parents=True)
            write_synthetic_jpeg(root / "top.jpg", (20, 40, 60))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])

            tree = service.list_root_tree()[0]
            self.assertEqual(1, tree["asset_count"])
            conn = service.require_conn()
            from backend.app.domains.roots.root_tree_service import ensure_asset_folder_index

            signature = conn.execute(
                "SELECT COUNT(*) AS count, MAX(updated_at) AS max_updated_at FROM assets WHERE root_id=?", (library_root["root_id"],)
            ).fetchone()
            ensure_asset_folder_index(
                conn,
                library_root["root_id"],
                (int(signature["count"] or 0), signature["max_updated_at"]),
                root_tree_cache={},
                root_tree_media_cache={},
            )
            rows = conn.execute(
                "SELECT folder_path, asset_count FROM asset_folders WHERE root_id=? ORDER BY folder_path",
                (library_root["root_id"],),
            ).fetchall()
            self.assertEqual([("", 1)], [(row["folder_path"], row["asset_count"]) for row in rows])

    def test_root_tree_rebuild_uses_isolated_write_connection(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir(parents=True)
            write_synthetic_jpeg(root / "first.jpg", (20, 40, 60))
            write_synthetic_jpeg(root / "second.jpg", (60, 40, 20))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])

            conn = service.require_conn()
            pending_cursor = conn.execute("SELECT relative_path FROM assets ORDER BY relative_path")
            self.assertEqual("first.jpg", pending_cursor.fetchone()["relative_path"])

            tree = service.list_root_tree()[0]

            self.assertEqual(2, tree["asset_count"])
            pending_cursor.close()
            rows = conn.execute(
                "SELECT folder_path, asset_count FROM asset_folders WHERE root_id=? ORDER BY folder_path",
                (library_root["root_id"],),
            ).fetchall()
            self.assertEqual([("", 2)], [(row["folder_path"], row["asset_count"]) for row in rows])


if __name__ == "__main__":
    unittest.main()
