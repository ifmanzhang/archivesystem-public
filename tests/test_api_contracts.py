from __future__ import annotations

import unittest
from types import SimpleNamespace
from typing import Any

from backend.app.api_models import (
    BulkTagsRequest,
    ImageAdjustmentsRequest,
    ResponseContractModel,
    VideoProcessRequest,
)
from backend.app.app_host.openapi_ids import create_operation_id_generator
from scripts.export_openapi_schema import _assert_schema_toolchain
from scripts.check_api_contracts import (
    EXPECTED_NON_JSON_MEDIA,
    EXPECTED_RESPONSES,
    FRONTEND_TYPES,
    IMAGE_CLUSTER_FRONTEND_MODELS,
    IMAGE_CLUSTER_FRONTEND_TYPES,
    IMAGE_ADJUSTMENT_REQUEST_FIELDS,
    JOBS_FRONTEND_MODELS,
    JOBS_FRONTEND_TYPES,
    STORAGE_FRONTEND_MODELS,
    STORAGE_FRONTEND_TYPES,
    VIDEO_JOB_ROUTES,
    VIDEO_PROCESS_REQUEST_FIELDS,
    app,
    _contains_schema_ref,
    _is_generic_json_schema,
)


class ApiContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.openapi = app.openapi()
        cls.schemas = cls.openapi["components"]["schemas"]
        cls.frontend_types = FRONTEND_TYPES.read_text(encoding="utf-8")
        cls.image_cluster_frontend_models = IMAGE_CLUSTER_FRONTEND_MODELS.read_text(encoding="utf-8")
        cls.jobs_frontend_models = JOBS_FRONTEND_MODELS.read_text(encoding="utf-8")
        cls.storage_frontend_models = STORAGE_FRONTEND_MODELS.read_text(encoding="utf-8")

    def test_key_routes_keep_named_response_models(self) -> None:
        for (method, path), schema_name in EXPECTED_RESPONSES.items():
            with self.subTest(route=f"{method.upper()} {path}"):
                operation = self.openapi["paths"][path][method]
                schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
                self.assertTrue(_contains_schema_ref(schema, schema_name), schema)

    def test_asset_response_contract_matches_frontend_shape(self) -> None:
        asset = self.schemas["AssetResponse"]["properties"]
        self.assert_schema_type(asset["asset_id"], "string")
        self.assert_schema_type(asset["root_id"], "string")
        self.assert_schema_type(asset["relative_path"], "string")
        self.assert_schema_type(asset["size_bytes"], "integer")
        self.assert_schema_type(asset["mtime_ns"], "integer")
        self.assert_schema_type(asset["media_type"], "string")
        self.assert_schema_type(asset["is_raw"], "boolean", nullable=True)
        self.assert_schema_type(asset["tags"], "array", nullable=True)
        self.assert_schema_type(asset["metadata"], "object", nullable=True)
        self.assertIn("export type Asset = {", self.frontend_types)
        self.assertIn("size_bytes: number;", self.frontend_types)

    def test_image_cluster_ui_models_have_feature_ownership(self) -> None:
        for type_name in IMAGE_CLUSTER_FRONTEND_TYPES:
            with self.subTest(type_name=type_name):
                declaration = f"export type {type_name} ="
                self.assertIn(declaration, self.image_cluster_frontend_models)
                self.assertNotIn(declaration, self.frontend_types)

    def test_jobs_ui_models_have_feature_ownership(self) -> None:
        for type_name in JOBS_FRONTEND_TYPES:
            with self.subTest(type_name=type_name):
                declaration = f"export type {type_name} ="
                self.assertIn(declaration, self.jobs_frontend_models)
                self.assertNotIn(declaration, self.frontend_types)

    def test_storage_ui_models_have_feature_ownership(self) -> None:
        for type_name in STORAGE_FRONTEND_TYPES:
            with self.subTest(type_name=type_name):
                declaration = f"export type {type_name} ="
                self.assertIn(declaration, self.storage_frontend_models)
                self.assertNotIn(declaration, self.frontend_types)

    def test_adjustment_request_has_one_stable_schema_and_legacy_extra_policy(self) -> None:
        matching_names = sorted(name for name in self.schemas if name.endswith("ImageAdjustmentsRequest"))
        self.assertEqual(["ImageAdjustmentsRequest"], matching_names)
        self.assertFalse([name for name in self.schemas if "__" in name])

        adjustment = self.schemas["ImageAdjustmentsRequest"]
        self.assertEqual(IMAGE_ADJUSTMENT_REQUEST_FIELDS, set(adjustment["properties"]))
        self.assertIsNot(True, adjustment.get("additionalProperties"))
        self.assert_contains_ref(adjustment["properties"]["curves"], "CurveSetRequest")
        self.assert_ref(
            self.openapi["paths"]["/api/assets/{asset_id}/adjustments"]["put"]["requestBody"]["content"]["application/json"]["schema"],
            "ImageAdjustmentsRequest",
        )
        self.assert_contains_ref(
            self.schemas["AdjustmentRenderRequest"]["properties"]["adjustments"],
            "ImageAdjustmentsRequest",
        )
        self.assert_ref(
            self.schemas["AdjustmentPresetCreateRequest"]["properties"]["adjustments"],
            "ImageAdjustmentsRequest",
        )

        ignored = ImageAdjustmentsRequest(exposure=1.5, future_adjustment=7)
        ignored_payload = ignored.model_dump() if hasattr(ignored, "model_dump") else ignored.dict()
        self.assertNotIn("future_adjustment", ignored_payload)
        extensible = BulkTagsRequest(asset_ids=[], tags=[], future_option=7)
        self.assertEqual(7, getattr(extensible, "future_option"))
        response = ResponseContractModel(future_response_field=7)
        self.assertEqual(7, getattr(response, "future_response_field"))

    def test_video_job_routes_keep_one_stable_request_payload(self) -> None:
        request_schema = self.schemas["VideoProcessRequest"]
        self.assertEqual(
            VIDEO_PROCESS_REQUEST_FIELDS,
            set(request_schema["properties"]),
        )
        self.assertIsNot(True, request_schema.get("additionalProperties"))
        self.assertEqual(False, request_schema["properties"]["force"].get("default"))

        for path in VIDEO_JOB_ROUTES:
            with self.subTest(path=path):
                operation = self.openapi["paths"][path]["post"]
                self.assert_ref(
                    operation["requestBody"]["content"]["application/json"]["schema"],
                    "VideoProcessRequest",
                )
                self.assert_ref(
                    operation["responses"]["200"]["content"]["application/json"]["schema"],
                    "QueuedJobResponse",
                )

        accepted = VideoProcessRequest(
            cut_threshold=0.0,
            gradual_threshold=1.0,
            min_shot_frames=1,
            merge_gap_frames=0,
            sample_interval_seconds=0.25,
            min_segment_seconds=1.0,
            target_segment_seconds=2.0,
            max_segment_seconds=3.0,
            keyframes_per_segment=1,
            asset_ids=["must-not-cross-http-boundary"],
            future_option="ignored",
        )
        accepted_payload = accepted.model_dump() if hasattr(accepted, "model_dump") else accepted.dict()
        self.assertEqual(VIDEO_PROCESS_REQUEST_FIELDS, set(accepted_payload))
        self.assertEqual(0.0, accepted_payload["cut_threshold"])
        self.assertEqual(0, accepted_payload["merge_gap_frames"])
        self.assertNotIn("asset_ids", accepted_payload)
        self.assertNotIn("future_option", accepted_payload)

    def test_stream_and_binary_operations_do_not_advertise_empty_json(self) -> None:
        for (method, path, status), expected_media in EXPECTED_NON_JSON_MEDIA.items():
            with self.subTest(operation=f"{method.upper()} {path} {status}"):
                response = self.openapi["paths"][path][method]["responses"][status]
                content = response.get("content", {})
                self.assertNotIn("application/json", content)
                self.assertEqual(set(expected_media), set(content))
                for media_type, expected_format in expected_media.items():
                    schema = content[media_type]["schema"]
                    self.assertEqual("string", schema.get("type"))
                    if expected_format:
                        self.assertEqual(expected_format, schema.get("format"))

    def test_successful_json_operations_use_named_or_typed_schemas(self) -> None:
        checked = 0
        for path, path_item in self.openapi["paths"].items():
            for method, operation in path_item.items():
                if method not in {"get", "post", "put", "patch", "delete"}:
                    continue
                for status, response in operation.get("responses", {}).items():
                    if not str(status).startswith("2"):
                        continue
                    content = response.get("content", {})
                    if "application/json" not in content:
                        continue
                    checked += 1
                    schema = content["application/json"].get("schema")
                    with self.subTest(operation=f"{method.upper()} {path} {status}"):
                        self.assertFalse(_is_generic_json_schema(schema), schema)
        self.assertGreater(checked, 0)
        self.assertTrue(_is_generic_json_schema(True))
        self.assertFalse(_is_generic_json_schema(False))
        self.assertTrue(_is_generic_json_schema({}))
        self.assertTrue(_is_generic_json_schema({"type": "object", "additionalProperties": True}))
        self.assertTrue(_is_generic_json_schema({"type": "object", "properties": {}}))
        self.assertTrue(_is_generic_json_schema({"type": "array", "items": {}}))
        self.assertTrue(_is_generic_json_schema({"anyOf": []}))
        self.assertFalse(_is_generic_json_schema({"type": "object", "additionalProperties": {"type": "integer"}}))
        self.assertFalse(_is_generic_json_schema({"type": "array", "items": {"type": "string"}}))

    def test_operation_ids_are_contract_derived_unique_and_collision_checked(self) -> None:
        operation_ids = [
            operation["operationId"]
            for path in self.openapi["paths"].values()
            for method, operation in path.items()
            if method in {"get", "post", "put", "patch", "delete"}
        ]
        self.assertTrue(operation_ids)
        self.assertEqual(len(operation_ids), len(set(operation_ids)))
        for operation_id in operation_ids:
            self.assertRegex(operation_id, r"^(get|post|put|patch|delete)_[a-z0-9_]+$")
        self.assertEqual(
            "get_api_assets_by_asset_id",
            self.openapi["paths"]["/api/assets/{asset_id}"]["get"]["operationId"],
        )

        old_handler = SimpleNamespace(path="/api/assets/{asset_id}", methods={"GET"}, name="old_handler")
        renamed_handler = SimpleNamespace(path="/api/assets/{asset_id}", methods={"GET"}, name="renamed_handler")
        self.assertEqual(
            create_operation_id_generator()(old_handler),
            create_operation_id_generator()(renamed_handler),
        )
        collision_checked = create_operation_id_generator()
        collision_checked(SimpleNamespace(path="/api/foo-bar", methods={"GET"}))
        with self.assertRaisesRegex(RuntimeError, "operation id collision"):
            collision_checked(SimpleNamespace(path="/api/foo_bar", methods={"GET"}))

    def test_openapi_export_uses_the_pinned_schema_toolchain(self) -> None:
        _assert_schema_toolchain()

    def test_asset_page_and_job_progress_contracts_are_stable(self) -> None:
        page = self.schemas["AssetPageResponse"]["properties"]
        self.assert_schema_type(page["items"], "array")
        self.assert_ref(page["items"]["items"], "AssetResponse")
        self.assert_schema_type(page["total"], "integer")
        self.assert_schema_type(page["next_cursor"], "string", nullable=True)

        job = self.schemas["CanonicalJobResponse"]["properties"]
        self.assert_schema_type(job["job_id"], "string")
        self.assert_schema_type(job["job_kind"], "string")
        self.assert_schema_type(job["status"], "string")
        self.assert_schema_type(job["total_items"], "integer")
        self.assert_schema_type(job["processed_items"], "integer")
        self.assertIn("export type CanonicalJob = {", self.jobs_frontend_models)

    def test_job_controls_and_filters_are_canonical(self) -> None:
        for action in ("cancel", "pause", "resume"):
            operation = self.openapi["paths"][f"/api/jobs/{{job_id}}/{action}"]["post"]
            schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
            self.assertEqual("#/components/schemas/CanonicalJobResponse", schema.get("$ref"))
        parameters = {parameter["name"] for parameter in self.openapi["paths"]["/api/jobs"]["get"].get("parameters", [])}
        self.assertTrue({"limit", "status", "job_kind", "root_id"}.issubset(parameters))
        self.assertNotIn("ScanJobResponse", self.schemas)

    def test_storage_and_video_contracts_keep_nested_response_fields(self) -> None:
        storage = self.schemas["StorageSummaryResponse"]["properties"]
        self.assert_schema_type(storage["folder_path"], "string")
        self.assert_schema_type(storage["artifacts"], "object")
        self.assert_ref(storage["artifacts"]["additionalProperties"], "ArtifactSummaryItemResponse")
        self.assert_schema_type(storage["embeddings"], "object")
        self.assert_schema_type(storage["scan_jobs"], "object")

        health = self.schemas["StorageHealthResponse"]["properties"]
        for field in (
            "assets",
            "images",
            "missing_files",
            "thumbnails",
            "embeddings",
            "missing_vectors",
            "orphan_temp_video_proxy_folders",
            "orphan_temp_video_proxy_bytes",
            "legacy_video_proxy_files",
            "legacy_video_proxy_bytes",
        ):
            self.assert_schema_type(health[field], "integer")
        self.assert_ref(health["database"], "DatabaseStatsResponse")
        self.assert_ref(health["job_items"], "JobItemStatsResponse")
        job_items = self.schemas["JobItemStatsResponse"]["properties"]
        self.assert_schema_type(job_items["total"], "integer")
        self.assert_schema_type(job_items["by_stage_status"], "array")
        self.assert_ref(job_items["by_stage_status"]["items"], "JobItemStageStatusResponse")

        shots = self.schemas["VideoShotsResponse"]["properties"]
        self.assert_schema_type(shots["asset_id"], "string")
        self.assert_schema_type(shots["shots"], "array")
        self.assert_ref(shots["shots"]["items"], "VideoShotResponse")
        self.assertIn("export type StorageSummary = {", self.storage_frontend_models)
        self.assertIn("export type VideoShotsResponse = {", self.frontend_types)

    def test_diagnostics_contracts_are_stable(self) -> None:
        report = self.schemas["DiagnosticReportResponse"]["properties"]
        self.assert_schema_type(report["generated_at"], "string")
        self.assert_schema_type(report["overall_status"], "string")
        self.assert_schema_type(report["checks"], "array")
        self.assert_ref(report["checks"]["items"], "DiagnosticCheckResponse")
        self.assert_schema_type(report["actions"], "array")

        check = self.schemas["DiagnosticCheckResponse"]["properties"]
        for field in ("id", "category", "label", "status", "summary"):
            self.assert_schema_type(check[field], "string")
        self.assert_schema_type(check["details"], "object")
        self.assert_schema_type(check["evidence"], "array")

        plan = self.schemas["DiagnosticActionPlanResponse"]["properties"]
        for field in ("plan_id", "plan_hash", "action_id", "summary", "expires_at"):
            self.assert_schema_type(plan[field], "string")
        self.assert_schema_type(plan["destructive"], "boolean")
        self.assert_schema_type(plan["matched_items"], "integer")
        self.assert_schema_type(plan["matched_bytes"], "integer")
        self.assert_schema_type(plan["status"], "string")
        self.assert_schema_type(plan["result"], "object", nullable=True)
        self.assert_schema_type(plan["error_message"], "string", nullable=True)
        self.assert_schema_type(plan["matched_groups"], "array", nullable=True)
        self.assert_schema_type(plan["matched_types"], "array", nullable=True)
        self.assert_schema_type(plan["safety_notes"], "array", nullable=True)

        self.assertIn("export type DiagnosticReport = {", self.storage_frontend_models)
        self.assertIn("export type DiagnosticCheck = {", self.storage_frontend_models)
        self.assertIn("export type DiagnosticActionPlan = {", self.storage_frontend_models)
        self.assertIn("export type CleanupPlanGroup = {", self.storage_frontend_models)

    def test_import_preflight_contracts_are_stable(self) -> None:
        plan = self.schemas["ImportPreflightPlanResponse"]["properties"]
        for field in ("plan_id", "plan_hash", "status", "root_path", "expires_at", "created_at"):
            self.assert_schema_type(plan[field], "string")
        self.assert_schema_type(plan["media_types"], "array")
        self.assert_schema_type(plan["include_jpegs"], "boolean")
        self.assert_schema_type(plan["totals"], "object")
        self.assert_schema_type(plan["groups"], "array")
        self.assert_ref(plan["groups"]["items"], "ImportPreflightGroupResponse")
        self.assert_schema_type(plan["can_execute"], "boolean")

        group = self.schemas["ImportPreflightGroupResponse"]["properties"]
        for field in ("category", "label"):
            self.assert_schema_type(group[field], "string")
        for field in ("items", "bytes"):
            self.assert_schema_type(group[field], "integer")
        self.assert_schema_type(group["will_import"], "boolean")
        self.assert_schema_type(group["requires_decision"], "boolean")
        self.assert_schema_type(group["samples"], "array")
        self.assert_ref(group["samples"]["items"], "ImportPreflightItemSampleResponse")

        execute = self.schemas["ImportPreflightExecuteResponse"]["properties"]
        self.assert_schema_type(execute["queued"], "boolean")
        self.assert_schema_type(execute["status"], "string")
        for field in ("imported_files", "updated_files", "skipped_files"):
            self.assert_schema_type(execute[field], "integer")

        self.assertIn("export type ImportPreflightPlan = {", self.frontend_types)
        self.assertIn("export type ImportPreflightExecuteResult = {", self.frontend_types)

    def test_named_success_and_actual_wire_fields_are_declared(self) -> None:
        expected = {
            ("post", "/api/unlock"): "UnlockResponse",
            ("post", "/api/shutdown/prepare"): "ShutdownPrepareResponse",
            ("get", "/api/import-preflight/plans/{plan_id}/groups/{category}"): "ImportPreflightGroupResponse",
            ("post", "/api/jobs/{job_id}/items/ignore"): "JobItemsUpdatedResponse",
            ("post", "/api/jobs/{job_id}/items/resolve"): "JobItemsUpdatedResponse",
            ("post", "/api/roots/{root_id}/locate"): "LocateRootResponse",
        }
        for (method, path), schema_name in expected.items():
            with self.subTest(operation=f"{method.upper()} {path}"):
                schema = self.openapi["paths"][path][method]["responses"]["200"]["content"]
                self.assert_ref(schema["application/json"]["schema"], schema_name)

        unlock = self.schemas["UnlockResponse"]["properties"]
        self.assert_schema_type(unlock["unlocked"], "boolean")
        self.assert_schema_type(unlock["encrypted"], "boolean")
        self.assert_schema_type(unlock["collection"], "string")
        self.assert_schema_type(self.schemas["ShutdownPrepareResponse"]["properties"]["ok"], "boolean")
        self.assert_schema_type(self.schemas["JobItemsUpdatedResponse"]["properties"]["updated_items"], "integer")

        full_preview = self.schemas["FullPreviewResponse"]["properties"]
        self.assert_schema_type(full_preview["relative_path"], "string", nullable=True)
        self.assert_schema_type(full_preview["preview_url"], "string", nullable=True)
        embedding_verify = self.schemas["EmbeddingVerifyResponse"]["properties"]
        self.assert_schema_type(embedding_verify["restored_records"], "integer")

        candidate = self.schemas["RelinkCandidateResponse"]["properties"]
        for field in ("root_name", "file_format"):
            self.assert_schema_type(candidate[field], "string", nullable=True)
        self.assert_schema_type(candidate["asset_size_bytes"], "integer", nullable=True)

        locate = self.schemas["LocateRootResponse"]["properties"]
        self.assert_ref(locate["relink_stats"], "RelinkStatsResponse")
        relink_stats = self.schemas["RelinkStatsResponse"]["properties"]
        for field in ("restored", "missing", "needs_verify", "conflicts", "total"):
            self.assert_schema_type(relink_stats[field], "integer")

    def test_image_cluster_contracts_are_stable(self) -> None:
        job = self.schemas["ImageClusterJobResponse"]["properties"]
        for field in ("job_id", "root_id", "status", "scan_phase", "tightness"):
            self.assert_schema_type(job[field], "string")
        self.assert_schema_type(job["result_ready"], "boolean")
        self.assert_contains_ref(job["similarity_profile"], "ImageClusterSimilarityProfileResponse")
        for field in ("total_images", "vector_images", "missing_vectors", "cluster_count"):
            self.assert_schema_type(job[field], "integer", nullable=True)

        result = self.schemas["ImageClusterResultResponse"]["properties"]
        self.assert_ref(result["job"], "ImageClusterJobResponse")
        self.assert_contains_ref(result["similarity_profile"], "ImageClusterSimilarityProfileResponse")
        self.assert_schema_type(result["feature_availability"], "array")
        self.assert_ref(result["feature_availability"]["items"], "ImageClusterFeatureAvailabilityResponse")
        self.assert_contains_ref(result["weighted_similarity_summary"], "ImageClusterWeightedSimilaritySummaryResponse")
        self.assert_contains_ref(result["map_layout"], "ImageClusterMapLayoutResponse")
        self.assert_schema_type(result["map_nodes"], "array")
        self.assert_ref(result["map_nodes"]["items"], "ImageClusterMapNodeResponse")
        map_node = self.schemas["ImageClusterMapNodeResponse"]["properties"]
        for field in ("x", "y", "z"):
            self.assert_schema_type(map_node[field], "number")
        self.assert_schema_type(result["map_edges"], "array")
        self.assert_ref(result["map_edges"]["items"], "ImageClusterMapEdgeResponse")
        self.assert_schema_type(result["clusters"], "array")
        self.assert_ref(result["clusters"]["items"], "ImageClusterGroupResponse")
        self.assert_ref(result["singletons"], "ImageClusterSingletonSummaryResponse")

        page = self.schemas["ImageClusterGroupPageResponse"]["properties"]
        self.assert_schema_type(page["nodes"], "array")
        self.assert_ref(page["nodes"]["items"], "ImageClusterNodeResponse")
        self.assert_schema_type(page["edges"], "array")
        self.assert_ref(page["edges"]["items"], "ImageClusterEdgeResponse")

        run = self.schemas["ImageClusterRunResponse"]["properties"]
        self.assert_schema_type(run["run_id"], "string")
        self.assert_schema_type(run["status_counts"], "object")
        run_groups = self.schemas["ImageClusterRunGroupsResponse"]["properties"]
        self.assert_ref(run_groups["run"], "ImageClusterRunResponse")
        self.assert_ref(run_groups["items"]["items"], "ImageClusterGroupResponse")
        explanation = self.schemas["ImageClusterExplanationResponse"]["properties"]
        self.assert_ref(explanation["edges"]["items"], "ImageClusterExplanationEdgeResponse")
        action = self.schemas["ImageClusterBulkActionResponse"]["properties"]
        self.assert_schema_type(action["failed"], "array")

        self.assertIn("export type ImageClusterJob = {", self.image_cluster_frontend_models)
        self.assertIn("export type ImageClusterResult = {", self.image_cluster_frontend_models)
        self.assertIn(
            "export type ImageClusterGroupPage = {",
            self.image_cluster_frontend_models,
        )
        self.assertIn("export type ImageClusterRun = {", self.image_cluster_frontend_models)
        self.assertIn(
            "export type ImageClusterExplanation = {",
            self.image_cluster_frontend_models,
        )
        self.assertIn(
            "export type ImageClusterSimilarityProfile = {",
            self.image_cluster_frontend_models,
        )

    def test_bulk_catalog_contracts_are_stable(self) -> None:
        bulk_tags = self.schemas["BulkTagsResponse"]["properties"]
        self.assert_schema_type(bulk_tags["updated_count"], "integer")
        self.assert_ref(bulk_tags["failed"]["items"], "BulkActionFailureResponse")
        bulk_items = self.schemas["BulkCollectionItemsResponse"]["properties"]
        self.assert_schema_type(bulk_items["collection_id"], "string")
        self.assert_schema_type(bulk_items["added_count"], "integer")
        self.assert_ref(bulk_items["failed"]["items"], "BulkActionFailureResponse")
        with_items = self.schemas["CollectionWithItemsResponse"]["properties"]
        self.assert_ref(with_items["collection"], "CollectionResponse")

        self.assertIn("export type BulkTagsResponse = {", self.frontend_types)
        self.assertIn("export type BulkCollectionItemsResponse = {", self.frontend_types)
        self.assertIn("export type CollectionWithItemsResponse =", self.frontend_types)

    def test_archive_package_contracts_are_stable(self) -> None:
        plan = self.schemas["ArchivePackagePlanResponse"]["properties"]
        for field in ("plan_id", "plan_hash", "status", "package_name", "package_path", "expires_at"):
            self.assert_schema_type(plan[field], "string")
        for field in ("encrypted", "can_execute"):
            self.assert_schema_type(plan[field], "boolean")
        self.assert_schema_type(plan["estimated_bytes"], "integer")
        self.assert_schema_type(plan["contents"], "array")
        self.assert_ref(plan["contents"]["items"], "ArchivePackageContentResponse")
        self.assert_ref(plan["sevenzip"], "SevenZipStatusResponse")

        preflight = self.schemas["ArchivePackageRestorePreflightResponse"]["properties"]
        for field in ("status", "package_path", "encryption_mode"):
            self.assert_schema_type(preflight[field], "string")
        for field in ("readable", "encrypted", "compatible"):
            self.assert_schema_type(preflight[field], "boolean")
        self.assert_schema_type(preflight["errors"], "array")
        self.assert_schema_type(preflight["warnings"], "array")

        self.assertIn("export type ArchivePackagePlan = {", self.storage_frontend_models)
        self.assertIn(
            "export type ArchivePackageRestorePreflight = {",
            self.storage_frontend_models,
        )

    def assert_ref(self, schema: dict[str, Any], schema_name: str) -> None:
        self.assertEqual(f"#/components/schemas/{schema_name}", schema.get("$ref"))

    def assert_contains_ref(self, schema: dict[str, Any], schema_name: str) -> None:
        self.assertTrue(_contains_schema_ref(schema, schema_name), schema)

    def assert_schema_type(self, schema: dict[str, Any], expected: str, *, nullable: bool = False) -> None:
        types = self.schema_types(schema)
        self.assertIn(expected, types, schema)
        if nullable:
            self.assertIn("null", types, schema)
        else:
            self.assertNotIn("null", types, schema)

    def schema_types(self, schema: dict[str, Any]) -> set[str]:
        if "type" in schema:
            value = schema["type"]
            return set(value) if isinstance(value, list) else {value}
        if "anyOf" in schema:
            types: set[str] = set()
            for item in schema["anyOf"]:
                types.update(self.schema_types(item))
            return types
        return set()


if __name__ == "__main__":
    unittest.main()
