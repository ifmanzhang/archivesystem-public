from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any

import numpy as np

from backend.app.infrastructure.vector_store import VectorRecord
from backend.app.domains.assets.image_cluster_result_store import (
    image_cluster_result_path,
    read_image_cluster_result,
    write_image_cluster_result,
)
from backend.app.domains.assets.image_cluster_similarity import (
    DEFAULT_SIMILARITY_PRESET,
    SIMILARITY_FEATURES,
    image_cluster_similarity_profile,
    image_cluster_weighted_similarity_summary,
)
from backend.app.domains.assets.image_cluster_scope import (
    DEFAULT_LARGE_SCOPE_POLICY,
    DEFAULT_MISSING_VECTOR_POLICY,
    ImageClusterScopeRequest,
    collect_image_cluster_scope,
    image_cluster_scope_hash,
    image_cluster_scope_label,
)
from backend.app.domains.assets.image_cluster_feature_availability import image_cluster_feature_availability
from backend.app.domains.assets.image_cluster_feature_similarity import (
    ImageClusterProgressCallback,
    _continuous_similarity_matrix,
    _emit_progress,
    _exif_similarity,
    _exif_similarity_matrix,
    _feature_similarity_matrix,
    _hash_similarity_matrix,
    _normalized_matrix,
    _shot_time_similarity,
    _vectors_by_asset_id,
    _weighted_similarity_items,
)
from backend.app.domains.assets.image_cluster_embeddings import collect_active_image_embeddings
from backend.app.domains.assets.image_cluster_large_scope import build_large_scope_cluster_result
from backend.app.domains.assets.image_cluster_map import build_image_cluster_map_from_coordinates, build_image_cluster_map_result
from backend.app.domains.assets.image_cluster_layout import (
    _classical_mds_coordinates,
    _env_flag_enabled,
    _format_exit_code,
    _format_umap_process_failure,
    _normalize_coordinates,
    _trim_process_text,
    _umap_worker_env,
)
from backend.app.domains.assets.image_cluster_graph import (
    PREVIEW_EDGE_LIMIT,
    PREVIEW_NODE_LIMIT,
    _components_from_edges,
    _components_from_labels,
    _condensed_distances_from_similarity,
    _approx_cluster_items,
    _edges_from_similarity,
    _exact_cluster_items,
    _nearest_similarities,
    _representative_index,
    _similarity_threshold,
    _split_large_components,
    _summaries_from_components,
    _threshold_from_nearest,
    _top_k_edges,
    _top_k_edges_from_similarity,
)


EXACT_CLUSTER_LIMIT = 3000
UMAP_LAYOUT_TIMEOUT_SECONDS = 30
_UMAP_SUBPROCESS_FAILURE_REASON: str | None = None


def build_image_cluster_result(
    *,
    job_id: str,
    request: ImageClusterScopeRequest,
    assets: list[dict[str, Any]],
    embedding_rows: list[dict[str, Any]],
    vector_records: list[VectorRecord],
    model_id: str,
    qdrant_collection: str,
    generated_at: str,
    scope_label: str | None = None,
    feature_availability: list[dict[str, Any]] | None = None,
    feature_vectors_by_id: dict[str, dict[str, Any]] | None = None,
    temporary_feature_sets: dict[str, dict[str, Any]] | None = None,
    exact_limit: int = EXACT_CLUSTER_LIMIT,
    progress_callback: ImageClusterProgressCallback | None = None,
) -> dict[str, Any]:
    scope_hash = image_cluster_scope_hash(request, assets, model_id=model_id, qdrant_collection=qdrant_collection)
    asset_by_id = {str(row["asset_id"]): row for row in assets}
    primary_vectors, vector_warnings = _vectors_by_asset_id(embedding_rows, vector_records, feature_label="OpenCLIP")
    feature_vectors: dict[str, dict[str, Any]] = {"openclip": primary_vectors}
    for feature_id, vectors in (feature_vectors_by_id or {}).items():
        feature_vectors[str(feature_id)] = dict(vectors)
    similarity_profile = image_cluster_similarity_profile(request)
    feature_availability = feature_availability or image_cluster_feature_availability(
        request,
        vector_feature_counts={"openclip": len(primary_vectors)},
        total_images=len(assets),
    )
    weighted_similarity_summary = image_cluster_weighted_similarity_summary(similarity_profile, feature_availability)
    _emit_progress(progress_callback, "clustering_similarity", 0, 0, {"phase_label": "正在计算加权相似度"})
    large_scope = len(assets) > max(0, int(exact_limit))
    if large_scope:
        approximate = build_large_scope_cluster_result(
            assets,
            weights=weighted_similarity_summary.get("normalized_weights") or {},
            feature_vectors=feature_vectors,
            temporary_feature_sets=temporary_feature_sets or {},
            tightness=request.tightness,
            exact_limit=exact_limit,
            large_scope_policy=request.large_scope_policy,
            layout_coordinates=_layout_coordinates,
            progress_callback=progress_callback,
        )
        items = approximate.items
        clusters = approximate.clusters
        singletons = approximate.singletons
        algorithm_mode = "approx"
        feature_warnings = approximate.warnings
        map_layout, map_nodes, map_edges, map_warnings = build_image_cluster_map_from_coordinates(
            items,
            approximate.coordinates,
            clusters=clusters,
            singletons=singletons,
            method=approximate.layout_method,
        )
    else:
        items, similarity, feature_warnings = _weighted_similarity_items(
            assets,
            weights=weighted_similarity_summary.get("normalized_weights") or {},
            feature_vectors=feature_vectors,
            temporary_feature_sets=temporary_feature_sets or {},
            progress_callback=progress_callback,
        )
        algorithm_mode = "exact"
        if len(items) < 2:
            clusters = []
            singletons = [item["asset_id"] for item in items]
        else:
            _emit_progress(
                progress_callback,
                "clustering_exact",
                len(items),
                len(items),
                {"phase_label": "正在计算相似簇", "algorithm_mode": algorithm_mode},
            )
            clusters, singletons = _exact_cluster_items(items, similarity, request.tightness)
        _emit_progress(progress_callback, "map_layout", 0, len(items), {"phase_label": "正在生成三维聚类空间"})
        map_layout, map_nodes, map_edges, map_warnings = _build_map_result(
            items,
            similarity,
            clusters=clusters,
            singletons=singletons,
        )
        _emit_progress(progress_callback, "map_layout", len(items), len(items), {"phase_label": "正在生成三维聚类空间"})
    vector_images = len(items)
    missing_vectors = max(0, len(assets) - vector_images)
    clustered_images = sum(int(cluster["size"]) for cluster in clusters)
    unreadable_qdrant_vectors = 0
    dimension_mismatch_vectors = 0
    warnings = [*vector_warnings, *feature_warnings]
    warnings.extend(map_warnings)
    if unreadable_qdrant_vectors:
        warnings.append(f"有 {unreadable_qdrant_vectors} 张图片有向量记录，但 Qdrant 向量点不可读取，已按缺向量跳过。")
    if dimension_mismatch_vectors:
        warnings.append(f"有 {dimension_mismatch_vectors} 张图片的向量维度与当前模型不一致，已跳过。")
    similarity_profile = image_cluster_similarity_profile(request)
    feature_availability = feature_availability or image_cluster_feature_availability(
        request,
        vector_feature_counts={"openclip": vector_images},
        total_images=len(assets),
    )
    weighted_similarity_summary = image_cluster_weighted_similarity_summary(similarity_profile, feature_availability)
    return {
        "version": 1,
        "job_id": job_id,
        "generated_at": generated_at,
        "scope_hash": scope_hash,
        "scope_label": scope_label or image_cluster_scope_label(request),
        "root_id": request.root_id,
        "folder_path": request.folder_path or "",
        "tightness": request.tightness,
        "similarity_profile": similarity_profile,
        "feature_availability": feature_availability,
        "weighted_similarity_summary": weighted_similarity_summary,
        "missing_vector_policy": request.missing_vector_policy,
        "large_scope_policy": request.large_scope_policy,
        "algorithm_mode": algorithm_mode,
        "model_id": model_id,
        "qdrant_collection": qdrant_collection,
        "total_images": len(assets),
        "vector_images": vector_images,
        "missing_vectors": missing_vectors,
        "clustered_images": clustered_images,
        "singleton_images": len(singletons),
        "cluster_count": len(clusters),
        "map_layout": map_layout,
        "map_nodes": map_nodes,
        "map_edges": map_edges,
        "clusters": clusters,
        "singletons": singletons,
        "missing_asset_ids": sorted(set(asset_by_id) - {item["asset_id"] for item in items}),
        "warnings": warnings,
    }



def _build_map_result(
    items: list[dict[str, Any]],
    similarity: np.ndarray,
    *,
    clusters: list[dict[str, Any]],
    singletons: list[str],
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    return build_image_cluster_map_result(
        items,
        similarity,
        clusters=clusters,
        singletons=singletons,
        layout_coordinates=_layout_coordinates,
    )


def _layout_coordinates(similarity: np.ndarray) -> tuple[list[tuple[float, float, float]], str, list[str]]:
    size = int(similarity.shape[0]) if similarity.ndim == 2 else 0
    if size <= 0:
        return [], "empty", []
    if size == 1:
        return [(0.5, 0.5, 0.5)], "single", []
    if size == 2:
        return [(0.25, 0.5, 0.5), (0.75, 0.5, 0.5)], "two_point", []
    distance = np.clip(1.0 - similarity, 0.0, 2.0).astype(np.float32)
    np.fill_diagonal(distance, 0.0)
    if size < 10:
        return _normalize_coordinates(_classical_mds_coordinates(distance)), "classical_mds_small", []
    try:
        coordinates, warnings = _umap_coordinates_subprocess(distance)
        return _normalize_coordinates(coordinates), "umap", warnings
    except Exception as exc:
        coordinates = _classical_mds_coordinates(distance)
        return _normalize_coordinates(coordinates), "classical_mds_fallback", [f"UMAP 降维不可用，已使用确定性备用布局：{exc}"]


def _umap_coordinates_subprocess(distance: np.ndarray) -> tuple[np.ndarray, list[str]]:
    global _UMAP_SUBPROCESS_FAILURE_REASON
    if _env_flag_enabled("ARCHIVE_IMAGE_CLUSTER_DISABLE_UMAP"):
        raise RuntimeError("UMAP 降维已通过 ARCHIVE_IMAGE_CLUSTER_DISABLE_UMAP 禁用")
    if _UMAP_SUBPROCESS_FAILURE_REASON:
        raise RuntimeError(f"前一次 UMAP 子进程失败，本次直接跳过：{_UMAP_SUBPROCESS_FAILURE_REASON}")

    repo_root = Path(__file__).resolve().parents[4]
    with tempfile.TemporaryDirectory(prefix="archive-image-cluster-umap-") as temp_name:
        temp_dir = Path(temp_name)
        input_path = temp_dir / "distance.npy"
        output_path = temp_dir / "layout.json"
        np.save(input_path, distance.astype(np.float32))
        command = [
            sys.executable,
            "-m",
            "backend.app.domains.assets.umap_layout_worker",
            str(input_path),
            str(output_path),
        ]
        try:
            completed = subprocess.run(
                command,
                cwd=str(repo_root),
                env=_umap_worker_env(repo_root),
                capture_output=True,
                text=True,
                timeout=UMAP_LAYOUT_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired as exc:
            reason = f"UMAP 子进程超时 {UMAP_LAYOUT_TIMEOUT_SECONDS}s"
            if exc.stderr:
                reason = f"{reason}; stderr={_trim_process_text(exc.stderr)}"
            _UMAP_SUBPROCESS_FAILURE_REASON = reason
            raise RuntimeError(reason) from exc

        if completed.returncode != 0:
            reason = _format_umap_process_failure(completed)
            _UMAP_SUBPROCESS_FAILURE_REASON = reason
            raise RuntimeError(reason)
        if not output_path.exists():
            reason = "UMAP 子进程成功退出但没有写出 layout.json"
            _UMAP_SUBPROCESS_FAILURE_REASON = reason
            raise RuntimeError(reason)

        payload = json.loads(output_path.read_text(encoding="utf-8"))
        if payload.get("error"):
            reason = f"UMAP 子进程报告错误：{payload.get('error')}"
            _UMAP_SUBPROCESS_FAILURE_REASON = reason
            raise RuntimeError(reason)
        coordinates = np.asarray(payload.get("coordinates") or [], dtype=np.float32)
        if coordinates.shape != (distance.shape[0], 3):
            reason = f"UMAP 子进程坐标形状异常：{coordinates.shape}"
            _UMAP_SUBPROCESS_FAILURE_REASON = reason
            raise RuntimeError(reason)
        return coordinates, []
