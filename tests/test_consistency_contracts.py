from __future__ import annotations

from tests.scanner_fixtures import *
from backend.app.consistency_service import consistency_invalidation_targets, count_consistency_report
from backend.app.domains.assets.asset_listing_query import AssetFilterQuery, AssetListQuery


class ConsistencyContractsTest(unittest.TestCase):
    def test_consistency_invalidation_rules_name_required_count_surfaces(self) -> None:
        expected = {
            "scan_finish": ("stale", "refresh", "refresh", "job:scan:"),
            "thumbnail_rebuild": ("stale", "unchanged", "refresh", "job:thumbnail:"),
            "embedding_delete": ("stale", "unchanged", "refresh", "cleanup:"),
            "vector_delete": ("stale", "unchanged", "refresh", "cleanup:"),
            "cleanup_execute": ("stale", "unchanged", "refresh", "cleanup:"),
            "root_relink": ("stale", "refresh", "refresh", "relink:"),
        }
        for event, (coverage, folder_stats, storage_summary, prefix) in expected.items():
            rule = consistency_invalidation_targets(event)
            self.assertEqual(coverage, rule["coverage"])
            self.assertEqual(folder_stats, rule["folder_stats"])
            self.assertEqual(storage_summary, rule["storage_summary"])
            self.assertEqual(prefix, rule["stale_reason_prefix"])

    def test_scan_thumbnail_cleanup_keeps_folder_coverage_and_storage_counts_consistent(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            (root / "Day1").mkdir(parents=True)
            write_synthetic_jpeg(root / "Day1" / "one.jpg", (20, 40, 60))
            write_synthetic_jpeg(root / "Day1" / "two.jpg", (60, 40, 20))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])

            tree = service.list_root_tree()[0]
            self.assertEqual(2, tree["asset_count"])
            listing = AssetListQuery(filters=AssetFilterQuery(root_id=library_root["root_id"], folder_path="Day1"))
            self.assertEqual(2, service.list_assets(listing)["total"])
            self.assertEqual(0, service.storage_summary(root_id=library_root["root_id"])["artifacts"]["thumbnails"]["files"])
            service.thumbnail_coverage(root_id=library_root["root_id"], folder_path="Day1", verify=True)

            service.backfill_thumbnails(library_root["root_id"])
            stale_after_thumbnail = count_consistency_report(
                service.require_conn(),
                root_id=library_root["root_id"],
                folder_path="Day1",
                model_id=service.embedder.model_id,
                qdrant_collection=service.settings.qdrant_collection,
            )
            self.assertIn("job:thumbnail:completed", stale_after_thumbnail["stale_reasons"])
            self.assertEqual(2, service.thumbnail_coverage(root_id=library_root["root_id"])["generated_images"])
            self.assertEqual(2, service.storage_summary(root_id=library_root["root_id"])["artifacts"]["thumbnails"]["files"])

            plan = service.create_cleanup_plan(root_id=library_root["root_id"], folder_path="Day1", types=["thumbnails"])
            result = service.execute_cleanup_plan(plan["plan_id"], plan["plan_hash"])
            self.assertEqual("completed", result["status"])
            report = count_consistency_report(
                service.require_conn(),
                root_id=library_root["root_id"],
                folder_path="Day1",
                model_id=service.embedder.model_id,
                qdrant_collection=service.settings.qdrant_collection,
            )
            self.assertEqual(2, report["asset_listing_total"])
            self.assertEqual(0, report["storage_thumbnail_files"])
            self.assertIn("cleanup:completed", report["stale_reasons"])
            self.assertEqual(0, service.storage_summary(root_id=library_root["root_id"])["artifacts"]["thumbnails"]["files"])
            self.assertEqual(2, service.storage_health(root_id=library_root["root_id"])["missing_thumbnails"])
            self.assertEqual(2, service.list_root_tree()[0]["asset_count"])

    def test_relink_and_vector_delete_keep_folder_and_embedding_counts_consistent(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            old_folder = root / "OldDay"
            new_folder = root / "NewDay"
            old_folder.mkdir(parents=True)
            write_synthetic_jpeg(old_folder / "A001.jpg", (20, 40, 60))

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])
            self.assertEqual(1, service.embedding_coverage(root_id=library_root["root_id"])["indexed_images"])
            self.assertEqual(1, service.storage_summary(root_id=library_root["root_id"])["embeddings"]["points"])

            new_folder.mkdir()
            shutil.move(str(old_folder / "A001.jpg"), str(new_folder / "A001.jpg"))
            old_folder.rmdir()
            conn = service.require_conn()
            conn.execute("UPDATE assets SET file_status='missing', missing_since=CURRENT_TIMESTAMP")
            conn.commit()

            result = service.create_filename_relink_candidates(root_id=library_root["root_id"], search_path=str(root))
            candidates = service.list_relink_candidates(root_id=library_root["root_id"])
            accepted = service.accept_relink_candidate(candidates[0]["candidate_id"])

            self.assertEqual(1, result["created_candidates"])
            self.assertEqual("accepted", accepted["status"])
            relink_report = count_consistency_report(
                service.require_conn(),
                root_id=library_root["root_id"],
                model_id=service.embedder.model_id,
                qdrant_collection=service.settings.qdrant_collection,
            )
            self.assertIn("relink:accept_candidate", relink_report["stale_reasons"])
            listing = AssetListQuery(filters=AssetFilterQuery(root_id=library_root["root_id"], folder_path="NewDay"))
            self.assertEqual(1, service.list_assets(listing)["total"])
            self.assertEqual("NewDay", service.list_root_tree()[0]["tree"]["children"][0]["path"])

            plan = service.create_cleanup_plan(root_id=library_root["root_id"], folder_path="", types=["embeddings"])
            cleanup = service.execute_cleanup_plan(plan["plan_id"], plan["plan_hash"])
            self.assertEqual("completed", cleanup["status"])
            report = count_consistency_report(
                service.require_conn(),
                root_id=library_root["root_id"],
                model_id=service.embedder.model_id,
                qdrant_collection=service.settings.qdrant_collection,
            )
            self.assertEqual(0, report["storage_embedding_points"])
            self.assertIn("cleanup:completed", report["stale_reasons"])
            self.assertEqual(0, service.storage_summary(root_id=library_root["root_id"])["embeddings"]["points"])
            self.assertEqual(0, service.embedding_coverage(root_id=library_root["root_id"])["indexed_images"])
            self.assertEqual(set(), vector_store.point_ids("image_embeddings_v1"))


if __name__ == "__main__":
    unittest.main()
