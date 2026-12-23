from __future__ import annotations

import unittest
from pathlib import Path

from backend.app.domains.assets.asset_listing_query import AssetListQuery
from backend.app.infrastructure.vector_store import InMemoryVectorStore

from tests.test_scanner_contract import make_archive_service, make_settings, temporary_directory, write_synthetic_jpeg


class CatalogServiceTest(unittest.TestCase):
    def test_tags_and_collections_keep_existing_service_contract(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "photo.jpg", (20, 40, 80))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            asset = service.list_assets(AssetListQuery(page_size=1))["items"][0]

            updated = service.set_tags(asset["asset_id"], ["Keep", "portrait", "keep"])
            self.assertEqual(["keep", "portrait"], updated["tags"])
            self.assertEqual([{"tag": "keep", "count": 1}, {"tag": "portrait", "count": 1}], service.list_tags())

            collection_name = "\u7cbe\u9009"
            collection = service.create_collection(collection_name)
            item = service.add_to_collection(collection["collection_id"], asset["asset_id"])
            self.assertEqual(asset["asset_id"], item["asset_id"])
            collections = service.list_collections()
            self.assertEqual(collection_name, collections[0]["name"])
            self.assertEqual(1, collections[0]["count"])

    def test_bulk_tags_and_collection_items_report_partial_failures(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "a.jpg", (20, 40, 80))
            write_synthetic_jpeg(root / "b.jpg", (40, 80, 20))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            assets = service.list_assets(AssetListQuery(page_size=10))["items"]
            asset_ids = [asset["asset_id"] for asset in assets]

            append = service.asset_api_service().bulk_update_tags([*asset_ids, "missing"], ["Keep", "Trip"], mode="append")
            self.assertEqual(2, append["updated_count"])
            self.assertEqual([{"asset_id": "missing", "error": "asset not found"}], append["failed"])
            replace = service.asset_api_service().bulk_update_tags(asset_ids, ["Final"], mode="replace")
            self.assertEqual(2, replace["updated_count"])
            remove = service.asset_api_service().bulk_update_tags(asset_ids, ["Final"], mode="remove")
            self.assertEqual(2, remove["updated_count"])
            self.assertEqual([], service.list_tags())

            collection = service.create_collection("Bulk")
            first = service.asset_api_service().bulk_add_to_collection(collection["collection_id"], [*asset_ids, "missing"])
            self.assertEqual(2, first["added_count"])
            self.assertEqual(0, first["skipped_count"])
            self.assertEqual([{"asset_id": "missing", "error": "asset not found"}], first["failed"])
            second = service.asset_api_service().bulk_add_to_collection(collection["collection_id"], asset_ids)
            self.assertEqual(0, second["added_count"])
            self.assertEqual(2, second["skipped_count"])

            created = service.asset_api_service().create_collection_with_items("Created with items", asset_ids)
            self.assertEqual(2, created["added_count"])
            self.assertEqual("Created with items", created["collection"]["name"])


if __name__ == "__main__":
    unittest.main()
