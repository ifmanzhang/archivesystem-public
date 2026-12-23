from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from backend.app.dtos.storage import StorageCleanupAuditCountsDto, StorageCleanupFailure, StorageCleanupPayload
from backend.app.core.path_utils import folder_match_clause, normalize_cleanup_type
from backend.app.domains.video.video import VIDEO_KEYFRAME_TYPE, VIDEO_PROXY_TYPE


def normalized_cleanup_types(types: list[str]) -> list[str]:
    return sorted({normalize_cleanup_type(item) for item in types})


def cleanup_asset_scope(root_id: str | None, folder_path: str | None) -> tuple[str, list[Any]]:
    asset_where = ["r.status IN ('active', 'offline', 'removed')"]
    params: list[Any] = []
    if root_id:
        asset_where.append("a.root_id=?")
        params.append(root_id)
    folder_clause, folder_params = folder_match_clause(folder_path)
    if folder_clause:
        asset_where.append(folder_clause.removeprefix("AND "))
        params.extend(folder_params)
    return " AND ".join(asset_where), params


def cleanup_artifact_types(types: list[str]) -> list[str]:
    artifact_types: list[str] = []
    if "thumbnails" in types:
        artifact_types.extend(["thumbnail", "thumbnail_jpeg"])
    if "full_previews" in types:
        artifact_types.extend(["full_preview", "full_preview_jpeg"])
    if "adjusted_previews" in types:
        artifact_types.append("adjusted_full_preview")
    if "video_proxies" in types:
        artifact_types.append(VIDEO_PROXY_TYPE)
    return artifact_types


def wants_video_keyframes(types: list[str]) -> bool:
    return "video_keyframes" in types


def video_keyframe_type_params() -> list[str]:
    return [VIDEO_KEYFRAME_TYPE, f"{VIDEO_KEYFRAME_TYPE}:%"]


def cleanup_plan_hash(payload: StorageCleanupPayload) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def cleanup_plan_expires_at(now: float | None = None) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime((now or time.time()) + 20 * 60))


def cleanup_audit_counts(
    *,
    deleted_artifacts: int,
    embeddings: int,
    scan_jobs: int,
    failures: list[StorageCleanupFailure],
) -> StorageCleanupAuditCountsDto:
    return {
        "deleted_artifacts": deleted_artifacts,
        "deleted_embeddings": embeddings - len([failure for failure in failures if failure["kind"] == "embedding"]),
        "deleted_scan_jobs": scan_jobs,
        "failures": failures,
    }
