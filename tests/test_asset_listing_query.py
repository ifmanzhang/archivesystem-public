from __future__ import annotations

from dataclasses import FrozenInstanceError, fields
from inspect import Parameter, signature
import unittest

from backend.app.api_services.assets import AssetApiService
from backend.app.domains.assets.asset_listing import list_assets
from backend.app.domains.assets.asset_listing_query import AssetFilterQuery, AssetListQuery
from backend.app.routes.assets import create_assets_router
from backend.app.service_facade_assets import ArchiveServiceAssetsFacadeMixin


class AssetListingQueryTest(unittest.TestCase):
    def test_filter_mapping_projects_only_the_explicit_contract(self) -> None:
        values = {
            "query": "harbour",
            "media_types": ["image"],
            "camera_model_include": ["A7V"],
            "is_raw": False,
            "root_id": "root-1",
            "folder_path": "Day 1",
            "page_size": 120,
            "unknown_filter": "ignored",
        }

        query = AssetFilterQuery.from_mapping(values)
        output = query.to_mapping()

        self.assertEqual(26, len(fields(AssetFilterQuery)))
        self.assertEqual("harbour", query.query)
        self.assertEqual(["A7V"], query.camera_model_include)
        self.assertIs(False, query.is_raw)
        self.assertEqual("Day 1", query.folder_path)
        self.assertNotIn("page_size", output)
        self.assertNotIn("unknown_filter", output)
        self.assertEqual(query, AssetFilterQuery.from_mapping(output))

    def test_list_mapping_separates_filters_from_listing_controls(self) -> None:
        values = {
            "query": "harbour",
            "saved_view_id": "saved-1",
            "quick_view_id": "missing_vectors",
            "sort_by": "shot_at",
            "sort_dir": "asc",
            "page": 3,
            "page_size": 120,
            "cursor": "next-page",
            "unknown_control": "ignored",
        }

        query = AssetListQuery.from_mapping(values)
        output = query.to_mapping()

        self.assertEqual(8, len(fields(AssetListQuery)))
        self.assertEqual("harbour", query.filters.query)
        self.assertEqual("saved-1", query.saved_view_id)
        self.assertEqual(3, query.page)
        self.assertEqual(120, query.page_size)
        self.assertNotIn("unknown_control", output)
        self.assertEqual(query, AssetListQuery.from_mapping(output))

    def test_queries_are_frozen_and_slotted(self) -> None:
        filters = AssetFilterQuery(root_id="root-1")
        query = AssetListQuery(filters=filters)

        self.assertFalse(hasattr(filters, "__dict__"))
        self.assertFalse(hasattr(query, "__dict__"))
        with self.assertRaises(FrozenInstanceError):
            filters.root_id = "root-2"  # type: ignore[misc]
        with self.assertRaises(FrozenInstanceError):
            query.page = 2  # type: ignore[misc]

    def test_list_mapping_preserves_zero_for_domain_clamping(self) -> None:
        query = AssetListQuery.from_mapping({"page": 0, "page_size": 0})

        self.assertEqual(0, query.page)
        self.assertEqual(0, query.page_size)

    def test_route_normalizes_transport_values_before_crossing_the_service_boundary(self) -> None:
        class CapturingService:
            def __init__(self) -> None:
                self.queries: list[AssetListQuery] = []

            def list_assets(self, query: AssetListQuery) -> dict[str, object]:
                self.queries.append(query)
                return {"items": [], "total": 0, "page": query.page, "page_size": query.page_size}

        service = CapturingService()
        router = create_assets_router(lambda: service)  # type: ignore[arg-type]
        endpoint = next(route.endpoint for route in router.routes if route.path == "/api/assets")  # type: ignore[attr-defined]

        result = endpoint(
            media_types=" image,video, ",
            camera_model_include=" A7V, X100V ",
            shot_year_exclude="2024, 2025",
            page=2,
            page_size=75,
            svc=service,
        )

        self.assertEqual({"items": [], "total": 0, "page": 2, "page_size": 75}, result)
        self.assertEqual(1, len(service.queries))
        query = service.queries[0]
        self.assertEqual(["image", "video"], query.filters.media_types)
        self.assertEqual(["A7V", "X100V"], query.filters.camera_model_include)
        self.assertEqual(["2024", "2025"], query.filters.shot_year_exclude)

    def test_service_and_domain_boundaries_do_not_accept_keyword_bags(self) -> None:
        boundaries = [AssetApiService.list_assets, ArchiveServiceAssetsFacadeMixin.list_assets, list_assets]
        for boundary in boundaries:
            parameters = signature(boundary).parameters.values()
            self.assertFalse(any(parameter.kind is Parameter.VAR_KEYWORD for parameter in parameters), boundary.__qualname__)


if __name__ == "__main__":
    unittest.main()
