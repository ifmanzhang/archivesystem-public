from __future__ import annotations

import ast
import importlib
import inspect
from pathlib import Path
import pkgutil
import tempfile
import unittest

import backend.app.api_models as api_models
import backend.app.routes as routes_package
from backend.app.api_models import AssetResponse, IgnoreExtraRequestModel
from backend.app.core.config import Settings
from backend.app.infrastructure.openclip.embedder import create_embedder
from backend.app.infrastructure.vector_store import InMemoryVectorStore
from pydantic import BaseModel


PUBLIC_SYMBOLS = {
    "backend.app.core.config": ("Settings", "load_settings"),
    "backend.app.core.errors": ("LockedError", "NotFoundError"),
    "backend.app.infrastructure.sqlite.database": ("connect_database", "init_schema"),
    "backend.app.infrastructure.sqlite.migrations": ("migrate_schema",),
    "backend.app.infrastructure.openclip.embedder": ("create_embedder",),
    "backend.app.infrastructure.vector_store": ("InMemoryVectorStore", "QdrantVectorStore"),
    "backend.app.infrastructure.exiftool.metadata": ("extract_metadata", "normalize_exiftool_record"),
    "backend.app.domains.copy_verify.copy_verify": ("copy_and_verify_file", "enumerate_source_items"),
    "backend.app.domains.roots.folder_stats": ("cached_folder_facets",),
    "backend.app.domains.thumbnails.derivatives": ("thumbnail_bytes", "full_preview_result"),
    "backend.app.domains.video.video": (
        "VideoAssetRow",
        "VideoKeyframeRecord",
        "VideoProcessResult",
        "process_video_asset",
    ),
    "backend.app.maintenance.coverage": (
        "embedding_coverage",
        "mark_coverage_snapshots_stale",
        "thumbnail_coverage",
    ),
    "backend.app.dtos": ("AssetPublic", "JobRow", "StorageCleanupPlanDto", "VideoStageResultDto"),
}


ROUTE_REQUEST_MODEL_MODULES = {
    "AdjustmentPresetCreateRequest": "adjustments",
    "AdjustmentPresetUpdateRequest": "adjustments",
    "AdjustmentCopyRequest": "adjustments",
    "AdjustmentPresetApplyRequest": "adjustments",
    "AdjustmentRenderRequest": "adjustments",
    "AdjustmentApplyToRequest": "adjustments",
    "ArchivePackageExecuteRequest": "archive_packages",
    "ArchivePackageRestorePreflightRequest": "archive_packages",
    "FullPreviewRequest": "assets",
    "TagsRequest": "catalog",
    "CollectionRequest": "catalog",
    "CollectionItemRequest": "catalog",
    "CopyJobRequest": "copy_verify",
    "DiagnosticActionPlanRequest": "diagnostics",
    "DiagnosticActionExecuteRequest": "diagnostics",
    "DiagnosticReportSaveRequest": "diagnostics",
    "ImportPreflightPlanRequest": "import_preflight",
    "ImportPreflightExecuteRequest": "import_preflight",
    "ScanRequest": "jobs",
    "ThumbnailBackfillRequest": "jobs",
    "EmbeddingBackfillRequest": "jobs",
    "MetadataBackfillRequest": "jobs",
    "EmbeddingVerifyRequest": "jobs",
    "RuntimeJobItemCreateRequest": "jobs",
    "RuntimeJobCreateRequest": "jobs",
    "RuntimeRetryRequest": "jobs",
    "RuntimeItemActionRequest": "jobs",
    "RootRequest": "roots",
    "RootLocateRequest": "roots",
    "DirectoryPickRequest": "roots",
    "RelinkScanRequest": "roots",
    "RelinkHashRequest": "roots",
    "SavedViewCreateRequest": "saved_views",
    "SavedViewUpdateRequest": "saved_views",
    "SearchTextRequest": "search",
    "SearchSimilarRequest": "search",
    "StorageCleanupPlanRequest": "storage",
    "StorageCleanupExecuteRequest": "storage",
    "StorageMaintenanceRequest": "storage",
    "VideoProcessRequest": "video",
    "VideoLutSelectionRequest": "video",
}


class PublicContractTest(unittest.TestCase):
    def test_api_models_are_an_explicit_domain_package(self) -> None:
        backend_app = Path(__file__).resolve().parents[1] / "backend" / "app"
        package_path = backend_app / "api_models"

        self.assertFalse((backend_app / "api_models.py").exists())
        self.assertTrue((package_path / "__init__.py").is_file())
        self.assertFalse(hasattr(api_models, "ContractModel"))
        self.assertEqual(173, len(api_models.__all__))
        self.assertNotIn("ContractModel", api_models.__all__)
        self.assertEqual(len(api_models.__all__), len(set(api_models.__all__)))

        declarations: dict[str, str] = {}
        duplicates: list[str] = []
        for path in sorted(package_path.glob("*.py")):
            if path.name == "__init__.py":
                continue
            module_name = f"backend.app.api_models.{path.stem}"
            parsed = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in parsed.body:
                names: list[str] = []
                if isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                    names = [node.name]
                elif isinstance(node, ast.Assign):
                    names = [target.id for target in node.targets if isinstance(target, ast.Name) and not target.id.startswith("_")]
                for name in names:
                    if name in declarations:
                        duplicates.append(name)
                    declarations[name] = module_name

        self.assertEqual([], duplicates)
        self.assertEqual(set(declarations), set(api_models.__all__))
        for name, module_name in declarations.items():
            with self.subTest(export=name):
                declaring_module = importlib.import_module(module_name)
                self.assertIs(getattr(api_models, name), getattr(declaring_module, name))

    def test_route_request_models_are_owned_by_domain_model_modules(self) -> None:
        self.assertEqual(41, len(ROUTE_REQUEST_MODEL_MODULES))
        for name, module_suffix in ROUTE_REQUEST_MODEL_MODULES.items():
            with self.subTest(request_model=name):
                model = getattr(api_models, name)
                self.assertEqual(f"backend.app.api_models.{module_suffix}", model.__module__)
                self.assertTrue(issubclass(model, IgnoreExtraRequestModel))
                self.assertEqual("ignore", model.model_config.get("extra"))

    def test_route_modules_do_not_declare_pydantic_models(self) -> None:
        local_models: list[str] = []
        for module_info in pkgutil.iter_modules(routes_package.__path__):
            if module_info.name.startswith("_"):
                continue
            module_name = f"{routes_package.__name__}.{module_info.name}"
            module = importlib.import_module(module_name)
            for name, cls in inspect.getmembers(module, inspect.isclass):
                if cls.__module__ == module_name and issubclass(cls, BaseModel):
                    local_models.append(f"{module_name}.{name}")

        self.assertEqual([], local_models)

    def test_canonical_package_surfaces_export_supported_symbols(self) -> None:
        missing: list[str] = []
        for module_name, symbols in PUBLIC_SYMBOLS.items():
            module = importlib.import_module(module_name)
            missing.extend(f"{module_name}.{symbol}" for symbol in symbols if not hasattr(module, symbol))
        self.assertEqual([], missing)

    def test_public_asset_schema_hides_materialized_query_columns(self) -> None:
        fields = set(AssetResponse.model_fields)
        self.assertIn("shot_at", fields)
        self.assertTrue({"shot_date", "shot_year", "shot_month", "shot_day"}.isdisjoint(fields))

    def test_deterministic_embedder_factory_remains_usable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            settings = Settings(
                app_data=base / "app-data",
                qdrant_url="http://127.0.0.1:6333",
                qdrant_collection="architecture-test",
                embedding_dim=8,
                model_id="deterministic-test",
                bind_host="127.0.0.1",
                bind_port=8001,
                frontend_dist=base / "frontend",
                embedding_backend="deterministic",
            )
            embedder = create_embedder(settings)

        self.assertEqual("DeterministicLocalEmbedder", type(embedder).__name__)

    def test_in_memory_vector_store_keeps_collection_upsert_and_search_contract(self) -> None:
        store = InMemoryVectorStore()
        store.ensure_collection("architecture-test", 3)
        store.upsert_embedding(
            "architecture-test",
            "point-1",
            [1.0, 0.0, 0.0],
            {"asset_id": "asset-1"},
        )

        results = store.search_vector("architecture-test", [1.0, 0.0, 0.0], 1)

        self.assertEqual("point-1", results[0].embedding_id)
        self.assertEqual("asset-1", results[0].payload["asset_id"])


if __name__ == "__main__":
    unittest.main()
