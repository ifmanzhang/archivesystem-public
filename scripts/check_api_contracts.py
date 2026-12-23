from __future__ import annotations

import os
from pathlib import Path
import re
import sys
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_TYPES = REPO_ROOT / "frontend" / "src" / "types.ts"
IMAGE_CLUSTER_FRONTEND_MODELS = REPO_ROOT / "frontend" / "src" / "features" / "image-clusters" / "models.ts"
JOBS_FRONTEND_MODELS = REPO_ROOT / "frontend" / "src" / "features" / "jobs" / "models.ts"
STORAGE_FRONTEND_MODELS = REPO_ROOT / "frontend" / "src" / "features" / "storage" / "models.ts"

os.environ["ARCHIVE_EMBEDDING_BACKEND"] = "deterministic"
os.environ["ARCHIVE_APP_DATA"] = str(REPO_ROOT / ".test_tmp" / "api_contract_data")

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.main import app  # noqa: E402
from backend.app.app_host.openapi_ids import operation_id_for  # noqa: E402


EXPECTED_RESPONSES = {
    ("get", "/api/status"): "StatusResponse",
    ("post", "/api/unlock"): "UnlockResponse",
    ("post", "/api/shutdown/prepare"): "ShutdownPrepareResponse",
    ("get", "/api/assets"): "AssetPageResponse",
    ("get", "/api/assets/{asset_id}"): "AssetResponse",
    ("post", "/api/assets/{asset_id}/full-preview"): "FullPreviewResponse",
    ("post", "/api/assets/{asset_id}/adjusted-preview"): "FullPreviewResponse",
    ("get", "/api/assets/{asset_id}/adjustments"): "AssetAdjustmentResponse",
    ("put", "/api/assets/{asset_id}/adjustments"): "AssetAdjustmentResponse",
    ("delete", "/api/assets/{asset_id}/adjustments"): "AssetAdjustmentResponse",
    ("post", "/api/assets/{asset_id}/adjustments/apply-to"): "AdjustmentBatchResponse",
    ("post", "/api/assets/tags/bulk"): "BulkTagsResponse",
    ("get", "/api/adjustment-presets"): "AdjustmentPresetResponse",
    ("post", "/api/adjustment-presets"): "AdjustmentPresetResponse",
    ("get", "/api/adjustment-presets/{preset_id}"): "AdjustmentPresetResponse",
    ("put", "/api/adjustment-presets/{preset_id}"): "AdjustmentPresetResponse",
    ("delete", "/api/adjustment-presets/{preset_id}"): "AdjustmentPresetDeleteResponse",
    ("post", "/api/adjustment-presets/{preset_id}/apply-to"): "AdjustmentBatchResponse",
    ("get", "/api/metadata/facets"): "MetadataFacetsResponse",
    ("get", "/api/index/coverage"): "EmbeddingCoverageResponse",
    ("get", "/api/thumbnails/coverage"): "ThumbnailCoverageResponse",
    ("get", "/api/metadata/coverage"): "MetadataCoverageResponse",
    ("post", "/api/search/text"): "AssetResponse",
    ("post", "/api/search/similar"): "AssetResponse",
    ("get", "/api/roots/tree"): "LibraryRootTreeResponse",
    ("post", "/api/relink/scan"): "RelinkScanResponse",
    ("post", "/api/relink/hash-scan"): "RelinkHashScanResponse",
    ("post", "/api/roots/{root_id}/locate"): "LocateRootResponse",
    ("post", "/api/jobs"): "CanonicalJobResponse",
    ("get", "/api/jobs"): "CanonicalJobResponse",
    ("get", "/api/jobs/{job_id}"): "CanonicalJobResponse",
    ("get", "/api/jobs/{job_id}/items"): "CanonicalJobItemResponse",
    ("post", "/api/jobs/{job_id}/items/ignore"): "JobItemsUpdatedResponse",
    ("post", "/api/jobs/{job_id}/items/resolve"): "JobItemsUpdatedResponse",
    ("post", "/api/jobs/{job_id}/cancel"): "CanonicalJobResponse",
    ("post", "/api/jobs/{job_id}/pause"): "CanonicalJobResponse",
    ("post", "/api/jobs/{job_id}/resume"): "CanonicalJobResponse",
    ("get", "/api/jobs/{job_id}/failure-summary"): "JobFailureSummaryResponse",
    ("get", "/api/jobs/{job_id}/retry-plan"): "JobRetryPlanPreviewResponse",
    ("post", "/api/jobs/copy-verify"): "CopyJobDetailResponse",
    ("get", "/api/jobs/copy-verify"): "CopyJobResponse",
    ("get", "/api/jobs/copy-verify/{job_id}"): "CopyJobDetailResponse",
    ("get", "/api/storage/summary"): "StorageSummaryResponse",
    ("get", "/api/storage/health"): "StorageHealthResponse",
    ("get", "/api/storage/reconcile"): "StorageReconcileResponse",
    ("post", "/api/storage/maintenance"): "StorageMaintenanceResponse",
    ("post", "/api/storage/cleanup/plan"): "CleanupPlanResponse",
    ("post", "/api/storage/cleanup/execute"): "CleanupPlanResponse",
    ("post", "/api/archive-packages/plan"): "ArchivePackagePlanResponse",
    ("post", "/api/archive-packages/execute"): "ArchivePackagePlanResponse",
    ("post", "/api/archive-packages/restore-preflight"): "ArchivePackageRestorePreflightResponse",
    ("get", "/api/diagnostics"): "DiagnosticReportResponse",
    ("post", "/api/diagnostics/actions/{action_id}/plan"): "DiagnosticActionPlanResponse",
    ("post", "/api/diagnostics/actions/{action_id}/execute"): "DiagnosticActionPlanResponse",
    ("post", "/api/diagnostics/reports"): "DiagnosticReportSaveResponse",
    ("post", "/api/import-preflight/plan"): "ImportPreflightPlanResponse",
    ("post", "/api/import-preflight/execute"): "ImportPreflightExecuteResponse",
    ("get", "/api/import-preflight/plans/{plan_id}/groups/{category}"): "ImportPreflightGroupResponse",
    ("post", "/api/index/verify"): "EmbeddingVerifyResponse",
    ("post", "/api/image-clusters/jobs"): "ImageClusterJobResponse",
    ("get", "/api/image-clusters/jobs/{job_id}"): "ImageClusterResultResponse",
    ("get", "/api/image-clusters/jobs/{job_id}/clusters/{cluster_id}"): "ImageClusterGroupPageResponse",
    ("get", "/api/image-clusters/jobs/{job_id}/singletons"): "ImageClusterGroupPageResponse",
    ("get", "/api/image-clusters/runs/{run_id}"): "ImageClusterRunResponse",
    ("get", "/api/image-clusters/runs/{run_id}/groups"): "ImageClusterRunGroupsResponse",
    ("get", "/api/image-clusters/runs/{run_id}/groups/{group_id}"): "ImageClusterGroupResponse",
    ("get", "/api/image-clusters/runs/{run_id}/groups/{group_id}/explanation"): "ImageClusterExplanationResponse",
    ("post", "/api/image-clusters/runs/{run_id}/groups/{group_id}/decisions"): "ImageClusterDecisionResponse",
    ("post", "/api/image-clusters/runs/{run_id}/groups/{group_id}/save-collection"): "ImageClusterBulkActionResponse",
    ("post", "/api/image-clusters/runs/{run_id}/groups/{group_id}/tags"): "ImageClusterBulkActionResponse",
    ("post", "/api/image-clusters/runs/{run_id}/groups/bulk-decisions"): "ImageClusterBulkActionResponse",
    ("post", "/api/image-clusters/runs/{run_id}/refresh"): "ImageClusterRefreshResponse",
    ("post", "/api/collections/{collection_id}/items/bulk"): "BulkCollectionItemsResponse",
    ("post", "/api/collections/with-items"): "CollectionWithItemsResponse",
    ("post", "/api/videos/process"): "QueuedJobResponse",
    ("post", "/api/videos/proxy"): "QueuedJobResponse",
    ("post", "/api/videos/shot-detect"): "QueuedJobResponse",
    ("post", "/api/videos/keyframes"): "QueuedJobResponse",
    ("post", "/api/videos/embeddings"): "QueuedJobResponse",
    ("post", "/api/videos/cleanup-proxies"): "QueuedJobResponse",
    ("get", "/api/videos/{asset_id}/shots"): "VideoShotsResponse",
}

EXPECTED_FRONTEND_TYPES = {
    "Status",
    "Asset",
    "AssetPage",
    "AssetAdjustmentRecord",
    "AdjustmentBatchResult",
    "AdjustmentPreset",
    "AdjustmentPresetDeleteResult",
    "MetadataFacets",
    "EmbeddingCoverage",
    "ThumbnailCoverage",
    "MetadataCoverage",
    "LibraryRootTree",
    "CanonicalJobStatus",
    "CanonicalJob",
    "CanonicalJobItem",
    "JobFailureBucket",
    "JobFailureSummary",
    "JobRetryPlanPreview",
    "CopyJob",
    "StorageSummary",
    "StorageHealth",
    "StorageReconcile",
    "StorageMaintenance",
    "CleanupPlan",
    "CleanupPlanTypeBreakdown",
    "CleanupPlanGroup",
    "SevenZipStatus",
    "ArchivePackageContent",
    "ArchivePackagePlan",
    "ArchivePackageRestorePreflight",
    "DiagnosticStatus",
    "DiagnosticReport",
    "DiagnosticCheck",
    "DiagnosticAction",
    "DiagnosticActionPlan",
    "DiagnosticReportSaveResult",
    "ImportPreflightPlan",
    "ImportPreflightExecuteResult",
    "ImageClusterJob",
    "ImageClusterResult",
    "ImageClusterGroupPage",
    "ImageClusterRun",
    "ImageClusterRunGroups",
    "ImageClusterDecisionResponse",
    "ImageClusterActionBatch",
    "ImageClusterExplanation",
    "BulkTagsResponse",
    "BulkCollectionItemsResponse",
    "CollectionWithItemsResponse",
    "VideoShotsResponse",
}

IMAGE_CLUSTER_FRONTEND_TYPES = {
    "ImageClusterJob",
    "ImageClusterResult",
    "ImageClusterGroupPage",
    "ImageClusterRun",
    "ImageClusterRunGroups",
    "ImageClusterDecisionResponse",
    "ImageClusterActionBatch",
    "ImageClusterExplanation",
}

JOBS_FRONTEND_TYPES = {
    "CanonicalJobStatus",
    "CanonicalJob",
    "CanonicalJobItem",
    "JobFailureBucket",
    "JobFailureSummary",
    "JobRetryPlanPreview",
}

STORAGE_FRONTEND_TYPES = {
    "StorageHealth",
    "StorageSummary",
    "StorageReconcile",
    "StorageMaintenance",
    "CleanupPlan",
    "CleanupPlanTypeBreakdown",
    "CleanupPlanGroup",
    "SevenZipStatus",
    "ArchivePackageContent",
    "ArchivePackagePlan",
    "ArchivePackageRestorePreflight",
    "DiagnosticStatus",
    "DiagnosticCheck",
    "DiagnosticAction",
    "DiagnosticReport",
    "DiagnosticActionPlan",
    "DiagnosticReportSaveResult",
}

EXPECTED_NON_JSON_MEDIA: dict[tuple[str, str, str], dict[str, str | None]] = {
    ("get", "/api/jobs/events", "200"): {"text/event-stream": None},
    ("get", "/api/jobs/copy-verify/events", "200"): {"text/event-stream": None},
    ("get", "/api/import-preflight/items/{item_id}/preview", "200"): {"image/*": "binary"},
    ("get", "/api/assets/{asset_id}/thumbnail", "200"): {"image/jpeg": "binary"},
    ("get", "/api/assets/{asset_id}/preview", "200"): {"image/*": "binary"},
    ("get", "/api/assets/{asset_id}/adjusted-preview", "200"): {"image/jpeg": "binary"},
    ("get", "/api/videos/{asset_id}/proxy", "200"): {"video/mp4": "binary"},
    ("get", "/api/videos/{asset_id}/keyframe", "200"): {"image/jpeg": "binary"},
    ("get", "/api/videos/{asset_id}/stream", "200"): {
        "video/*": "binary",
        "application/octet-stream": "binary",
    },
    ("get", "/api/videos/{asset_id}/stream", "206"): {
        "video/*": "binary",
        "application/octet-stream": "binary",
    },
}

IMAGE_ADJUSTMENT_REQUEST_FIELDS = {
    "temperature_kelvin",
    "temperature",
    "tint",
    "exposure_ev",
    "exposure",
    "contrast",
    "saturation",
    "curves",
}

VIDEO_PROCESS_REQUEST_FIELDS = {
    "root_id",
    "folder_path",
    "asset_id",
    "limit",
    "force",
    "shot_detector",
    "cut_threshold",
    "gradual_threshold",
    "min_shot_frames",
    "merge_gap_frames",
    "sample_interval_seconds",
    "min_segment_seconds",
    "target_segment_seconds",
    "max_segment_seconds",
    "keyframes_per_segment",
}

VIDEO_JOB_ROUTES = (
    "/api/videos/process",
    "/api/videos/proxy",
    "/api/videos/shot-detect",
    "/api/videos/keyframes",
    "/api/videos/embeddings",
    "/api/videos/cleanup-proxies",
)

EXPECTED_WIRE_SCHEMA_FIELDS = {
    "UnlockResponse": {"unlocked", "encrypted", "collection"},
    "ShutdownPrepareResponse": {"ok"},
    "JobItemsUpdatedResponse": {"updated_items"},
    "ImportPreflightGroupResponse": {
        "category",
        "label",
        "items",
        "bytes",
        "will_import",
        "requires_decision",
        "samples",
    },
    "FullPreviewResponse": {"relative_path", "preview_url"},
    "EmbeddingVerifyResponse": {"restored_records"},
    "DiagnosticActionPlanResponse": {"status", "result", "error_message"},
    "RelinkCandidateResponse": {"root_name", "asset_size_bytes", "file_format"},
    "LocateRootResponse": {"relink_stats"},
    "RelinkStatsResponse": {"restored", "missing", "needs_verify", "conflicts", "total"},
    "StorageHealthResponse": {
        "orphan_temp_video_proxy_folders",
        "orphan_temp_video_proxy_bytes",
        "legacy_video_proxy_files",
        "legacy_video_proxy_bytes",
        "database",
        "job_items",
    },
}


def main() -> int:
    openapi = app.openapi()
    errors: list[str] = []

    for (method, path), schema_name in EXPECTED_RESPONSES.items():
        operation = openapi.get("paths", {}).get(path, {}).get(method)
        if not operation:
            errors.append(f"missing OpenAPI operation {method.upper()} {path}")
            continue
        response_schema = operation.get("responses", {}).get("200", {}).get("content", {}).get("application/json", {}).get("schema", {})
        if not _contains_schema_ref(response_schema, schema_name):
            errors.append(f"{method.upper()} {path} does not reference {schema_name}")

    for (method, path, status), expected_media in EXPECTED_NON_JSON_MEDIA.items():
        response = openapi.get("paths", {}).get(path, {}).get(method, {}).get("responses", {}).get(status, {})
        content = response.get("content", {})
        if "application/json" in content:
            errors.append(f"{method.upper()} {path} {status} incorrectly advertises application/json")
        if set(content) != set(expected_media):
            errors.append(f"{method.upper()} {path} {status} media mismatch: expected {sorted(expected_media)}, got {sorted(content)}")
            continue
        for media_type, expected_format in expected_media.items():
            schema = content[media_type].get("schema", {})
            if schema.get("type") != "string":
                errors.append(f"{method.upper()} {path} {status} {media_type} is not a string body")
            if expected_format and schema.get("format") != expected_format:
                errors.append(f"{method.upper()} {path} {status} {media_type} does not use format={expected_format}")

    schemas = openapi.get("components", {}).get("schemas", {})
    adjustment_names = sorted(name for name in schemas if name.endswith("ImageAdjustmentsRequest"))
    if adjustment_names != ["ImageAdjustmentsRequest"]:
        errors.append(f"unstable image adjustment request schemas: {', '.join(adjustment_names) or 'none'}")
    adjustment_fields = set(schemas.get("ImageAdjustmentsRequest", {}).get("properties", {}))
    if adjustment_fields != IMAGE_ADJUSTMENT_REQUEST_FIELDS:
        errors.append(f"ImageAdjustmentsRequest field mismatch: expected {sorted(IMAGE_ADJUSTMENT_REQUEST_FIELDS)}, got {sorted(adjustment_fields)}")

    video_process_fields = set(schemas.get("VideoProcessRequest", {}).get("properties", {}))
    if video_process_fields != VIDEO_PROCESS_REQUEST_FIELDS:
        errors.append(f"VideoProcessRequest field mismatch: expected {sorted(VIDEO_PROCESS_REQUEST_FIELDS)}, got {sorted(video_process_fields)}")
    for path in VIDEO_JOB_ROUTES:
        request_schema = (
            openapi.get("paths", {}).get(path, {}).get("post", {}).get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {})
        )
        if not _contains_schema_ref(request_schema, "VideoProcessRequest"):
            errors.append(f"POST {path} does not reference VideoProcessRequest")

    for schema_name, expected_fields in EXPECTED_WIRE_SCHEMA_FIELDS.items():
        actual_fields = set(schemas.get(schema_name, {}).get("properties", {}))
        missing_fields = expected_fields - actual_fields
        if missing_fields:
            errors.append(f"{schema_name} missing actual wire fields: {', '.join(sorted(missing_fields))}")

    for path, path_item in openapi.get("paths", {}).items():
        for method, operation in path_item.items():
            if method not in {"get", "post", "put", "patch", "delete"}:
                continue
            for status, response in operation.get("responses", {}).items():
                if not str(status).startswith("2"):
                    continue
                content = response.get("content", {})
                if "application/json" not in content:
                    continue
                schema = content["application/json"].get("schema")
                if _is_generic_json_schema(schema):
                    errors.append(f"{method.upper()} {path} {status} exposes an empty or generic JSON success schema")

    operation_ids: list[str] = []
    for path, path_item in openapi.get("paths", {}).items():
        for method, operation in path_item.items():
            if method not in {"get", "post", "put", "patch", "delete"}:
                continue
            operation_id = operation.get("operationId")
            expected_operation_id = operation_id_for(method, path)
            if operation_id != expected_operation_id:
                errors.append(f"{method.upper()} {path} operationId mismatch: expected {expected_operation_id!r}, got {operation_id!r}")
            if isinstance(operation_id, str):
                operation_ids.append(operation_id)
    if len(operation_ids) != len(set(operation_ids)):
        errors.append("OpenAPI operationId values are not unique")

    frontend_text = FRONTEND_TYPES.read_text(encoding="utf-8")
    image_cluster_models_text = IMAGE_CLUSTER_FRONTEND_MODELS.read_text(encoding="utf-8")
    jobs_models_text = JOBS_FRONTEND_MODELS.read_text(encoding="utf-8")
    storage_models_text = STORAGE_FRONTEND_MODELS.read_text(encoding="utf-8")
    for type_name in sorted(EXPECTED_FRONTEND_TYPES):
        if type_name in IMAGE_CLUSTER_FRONTEND_TYPES:
            owner_text = image_cluster_models_text
        elif type_name in JOBS_FRONTEND_TYPES:
            owner_text = jobs_models_text
        elif type_name in STORAGE_FRONTEND_TYPES:
            owner_text = storage_models_text
        else:
            owner_text = frontend_text
        if not _exports_frontend_type(owner_text, type_name):
            errors.append(f"frontend type missing: {type_name}")
    for type_name in sorted(IMAGE_CLUSTER_FRONTEND_TYPES | JOBS_FRONTEND_TYPES | STORAGE_FRONTEND_TYPES):
        if _exports_frontend_type(frontend_text, type_name):
            errors.append(f"frontend type has legacy owner frontend/src/types.ts: {type_name}")
    _check_frontend_type_fields(
        errors,
        openapi=openapi,
        frontend_text=frontend_text,
        schema_name="AssetResponse",
        type_name="Asset",
    )

    if errors:
        for error in errors:
            print(f"api contract check failed: {error}")
        return 1
    print("api contract check passed")
    return 0


def _contains_schema_ref(schema: Any, schema_name: str) -> bool:
    if isinstance(schema, dict):
        ref = schema.get("$ref")
        if isinstance(ref, str) and ref.rsplit("/", 1)[-1] == schema_name:
            return True
        return any(_contains_schema_ref(value, schema_name) for value in schema.values())
    if isinstance(schema, list):
        return any(_contains_schema_ref(value, schema_name) for value in schema)
    return False


def _is_generic_json_schema(schema: Any) -> bool:
    if schema is False:
        return False
    if schema is True:
        return True
    if not isinstance(schema, dict) or not schema:
        return True
    if "$ref" in schema or "enum" in schema or "const" in schema:
        return False

    for keyword in ("anyOf", "oneOf"):
        if keyword in schema:
            variants = schema[keyword]
            return not isinstance(variants, list) or not variants or any(_is_generic_json_schema(variant) for variant in variants)
    if "allOf" in schema:
        variants = schema["allOf"]
        return not isinstance(variants, list) or not variants or all(_is_generic_json_schema(variant) for variant in variants)

    schema_type = schema.get("type")
    if schema_type == "array":
        return _is_generic_json_schema(schema.get("items"))
    if schema_type != "object":
        return False

    properties = schema.get("properties")
    if isinstance(properties, dict) and properties:
        return False
    additional = schema.get("additionalProperties")
    if additional is False:
        return False
    return additional is None or additional is True or _is_generic_json_schema(additional)


def _check_frontend_type_fields(
    errors: list[str],
    *,
    openapi: dict[str, Any],
    frontend_text: str,
    schema_name: str,
    type_name: str,
) -> None:
    schema = openapi.get("components", {}).get("schemas", {}).get(schema_name, {})
    backend_fields = set(schema.get("properties", {}))
    frontend_fields = _frontend_type_fields(frontend_text, type_name)
    missing = backend_fields - frontend_fields
    extra = frontend_fields - backend_fields
    if missing:
        errors.append(f"frontend type {type_name} missing fields from {schema_name}: {', '.join(sorted(missing))}")
    if extra:
        errors.append(f"frontend type {type_name} has fields absent from {schema_name}: {', '.join(sorted(extra))}")


def _frontend_type_fields(frontend_text: str, type_name: str) -> set[str]:
    match = re.search(rf"export type {re.escape(type_name)}\s*=\s*\{{(?P<body>.*?)^\}};", frontend_text, re.M | re.S)
    if not match:
        return set()
    fields: set[str] = set()
    for line in match.group("body").splitlines():
        field = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)\??:", line)
        if field:
            fields.add(field.group(1))
    return fields


def _exports_frontend_type(frontend_text: str, type_name: str) -> bool:
    return (
        re.search(
            rf"\bexport\s+type\s+{re.escape(type_name)}\s*=",
            frontend_text,
        )
        is not None
    )


if __name__ == "__main__":
    raise SystemExit(main())
