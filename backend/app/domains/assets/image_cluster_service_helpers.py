from __future__ import annotations

from dataclasses import fields
from datetime import datetime, timezone
import json
import sqlite3
from typing import Any

from backend.app.core.errors import NotFoundError
from backend.app.core.config import Settings
from backend.app.domains.assets.image_clusters import (
    ImageClusterScopeRequest,
    collect_active_image_embeddings,
    image_cluster_feature_availability,
    image_cluster_scope_label,
    image_cluster_similarity_profile,
    image_cluster_weighted_similarity_summary,
)
from backend.app.domains.assets.saved_views import get_saved_view
from backend.app.domains.jobs.job_manager import JobManager


def _scope_request_from_payload(payload: Any) -> ImageClusterScopeRequest:
    values: dict[str, Any] = {}
    for field_info in fields(ImageClusterScopeRequest):
        if hasattr(payload, field_info.name):
            values[field_info.name] = _plain_payload_value(getattr(payload, field_info.name))
        elif isinstance(payload, dict) and field_info.name in payload:
            values[field_info.name] = _plain_payload_value(payload[field_info.name])
    return ImageClusterScopeRequest(**values)


def _plain_payload_value(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(exclude_none=True)
    if hasattr(value, "dict"):
        return value.dict(exclude_none=True)
    return value


def _similarity_progress(
    request: ImageClusterScopeRequest,
    *,
    vector_feature_counts: dict[str, int] | None = None,
    total_images: int | None = None,
    dinov2_enabled: bool = False,
) -> dict[str, Any]:
    profile = image_cluster_similarity_profile(request)
    availability = image_cluster_feature_availability(
        request,
        vector_feature_counts=vector_feature_counts,
        total_images=total_images,
        dinov2_enabled=dinov2_enabled,
    )
    return {
        "similarity_profile": profile,
        "feature_availability": availability,
        "weighted_similarity_summary": image_cluster_weighted_similarity_summary(profile, availability),
        "missing_vector_policy": request.missing_vector_policy,
        "large_scope_policy": request.large_scope_policy,
    }


def _vector_feature_counts(
    conn: sqlite3.Connection,
    assets: list[dict[str, Any]],
    *,
    primary_model_id: str,
    primary_collection: str,
    settings: Settings,
) -> dict[str, int]:
    openclip_rows, _missing_openclip = collect_active_image_embeddings(
        conn,
        assets,
        model_id=primary_model_id,
        qdrant_collection=primary_collection,
    )
    counts = {"openclip": len(openclip_rows)}
    if settings.dinov2_enabled:
        dinov2_rows, _missing_dinov2 = collect_active_image_embeddings(
            conn,
            assets,
            model_id=settings.dinov2_model_id,
            qdrant_collection=settings.dinov2_qdrant_collection,
        )
        counts["dinov2"] = len(dinov2_rows)
    return counts


def _feature_vectors_by_asset(embedding_rows: list[dict[str, Any]], vector_records: list[Any]) -> dict[str, list[float]]:
    record_by_id = {str(record.embedding_id): record for record in vector_records if getattr(record, "vector", None)}
    output: dict[str, list[float]] = {}
    for row in embedding_rows:
        record = record_by_id.get(str(row.get("embedding_id")))
        if not record:
            continue
        output[str(row.get("asset_id"))] = [float(value) for value in record.vector]
    return output


def _decode_progress(row: dict[str, Any]) -> dict[str, Any]:
    raw = row.get("progress_json")
    if not raw:
        return {}
    try:
        value = json.loads(str(raw))
    except (TypeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _job_has_result(row: dict[str, Any], progress: dict[str, Any]) -> bool:
    return row.get("status") == "completed" and _job_phase(row) == "result_ready" and bool(progress.get("result_path"))


def _job_response(
    row: dict[str, Any],
    *,
    progress: dict[str, Any] | None = None,
    result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    progress = progress if progress is not None else _decode_progress(row)
    source = result or progress
    return {
        "job_id": str(row.get("job_id") or ""),
        "root_id": str(row.get("root_id") or ""),
        # Keep the specialized image-cluster wire contract stable while the
        # canonical runtime uses ``queued`` internally.
        "status": "created" if row.get("status") == "queued" else str(row.get("status") or ""),
        "scan_phase": _job_phase(row),
        "run_id": source.get("run_id") or progress.get("run_id"),
        "tightness": str(source.get("tightness") or "standard"),
        "similarity_profile": source.get("similarity_profile"),
        "algorithm_mode": source.get("algorithm_mode"),
        "result_ready": _job_has_result(row, progress),
        "result_path": progress.get("result_path"),
        "total_images": _optional_int(source.get("total_images")),
        "vector_images": _optional_int(source.get("vector_images")),
        "missing_vectors": _optional_int(source.get("missing_vectors")),
        "clustered_images": _optional_int(source.get("clustered_images")),
        "singleton_images": _optional_int(source.get("singleton_images")),
        "cluster_count": _optional_int(source.get("cluster_count")),
        "error_message": row.get("error_message"),
        "progress": progress,
    }


def _job_phase(row: dict[str, Any]) -> str:
    return str(row.get("phase") or row.get("scan_phase") or "")


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _heartbeat(
    conn: sqlite3.Connection,
    job_id: str,
    *,
    phase: str,
    total: int,
    processed: int,
    progress: dict[str, Any],
) -> None:
    progress = {
        **progress,
        "processed": max(0, int(processed)),
        "total": max(0, int(total)),
    }
    JobManager(conn).heartbeat(
        job_id,
        scan_phase=phase,
        total_files=total,
        processed_files=processed,
        progress=progress,
    )


def _cluster_phase_label(phase: str) -> str:
    return {
        "clustering_similarity": "正在计算加权相似度",
        "clustering_exact": "正在计算相似簇",
        "clustering_approx": "正在计算相似簇",
        "map_layout": "正在生成三维聚类空间",
    }.get(phase, "正在分析聚类结果")


def _result_progress(result: dict[str, Any], result_path: str) -> dict[str, Any]:
    return {
        "scope_hash": result.get("scope_hash"),
        "scope_label": result.get("scope_label"),
        "tightness": result.get("tightness"),
        "similarity_profile": result.get("similarity_profile"),
        "feature_availability": result.get("feature_availability"),
        "weighted_similarity_summary": result.get("weighted_similarity_summary"),
        "missing_vector_policy": result.get("missing_vector_policy"),
        "large_scope_policy": result.get("large_scope_policy"),
        "target_folder_path": result.get("folder_path") or "",
        "phase": "result_ready",
        "phase_label": "聚类图谱已生成",
        "algorithm_mode": result.get("algorithm_mode"),
        "result_path": result_path,
        "run_id": result.get("run_id"),
        "total_images": int(result.get("total_images") or 0),
        "vector_images": int(result.get("vector_images") or 0),
        "missing_vectors": int(result.get("missing_vectors") or 0),
        "clustered_images": int(result.get("clustered_images") or 0),
        "singleton_images": int(result.get("singleton_images") or 0),
        "cluster_count": int(result.get("cluster_count") or 0),
        "warnings": list(result.get("warnings") or []),
    }


def _scope_label_from_request(conn: sqlite3.Connection, request: ImageClusterScopeRequest, *, total_images: int | None = None) -> str:
    if request.asset_ids and total_images is not None:
        return f"当前搜索结果：{total_images} 张图片"
    if request.saved_view_id:
        saved_view = get_saved_view(conn, request.saved_view_id)
        name = str(saved_view.get("name") or "").strip()
        return f"保存视图：{name}" if name else "保存视图"
    return image_cluster_scope_label(request)


def _node_response(asset: dict[str, Any], *, role: str, similarity: Any) -> dict[str, Any]:
    return {
        "asset": asset,
        "role": role,
        "similarity_to_representative": None if similarity is None else float(similarity),
    }


def _map_node_response(node: dict[str, Any], assets: dict[str, Any]) -> dict[str, Any]:
    asset_id = str(node.get("asset_id") or "")
    z_value = node.get("z")
    return {
        **node,
        "z": float(z_value) if isinstance(z_value, (int, float)) and not isinstance(z_value, bool) else 0.5,
        "asset": assets.get(asset_id),
    }


def _cluster_by_id(result: dict[str, Any], cluster_id: str) -> dict[str, Any]:
    for cluster in result.get("clusters", []):
        if str(cluster.get("cluster_id")) == cluster_id:
            return cluster
    raise NotFoundError("聚类簇不存在")
