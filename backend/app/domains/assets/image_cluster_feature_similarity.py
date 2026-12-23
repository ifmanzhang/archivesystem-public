from __future__ import annotations

from typing import Any, Callable

import numpy as np

from backend.app.infrastructure.vector_store import VectorRecord


ImageClusterProgressCallback = Callable[[str, int, int, dict[str, Any]], None]


def _vectors_by_asset_id(
    embedding_rows: list[dict[str, Any]],
    vector_records: list[VectorRecord],
    *,
    feature_label: str,
) -> tuple[dict[str, list[float]], list[str]]:
    record_by_id = {str(record.embedding_id): record for record in vector_records if record.vector}
    candidates: list[tuple[str, list[float], int]] = []
    dimension_counts: dict[int, int] = {}
    unreadable = 0
    for embedding in embedding_rows:
        record = record_by_id.get(str(embedding.get("embedding_id")))
        if not record:
            unreadable += 1
            continue
        vector = [float(value) for value in record.vector]
        vector_dim = len(vector)
        if vector_dim <= 0:
            unreadable += 1
            continue
        dimension_counts[vector_dim] = dimension_counts.get(vector_dim, 0) + 1
        candidates.append((str(embedding.get("asset_id")), vector, vector_dim))
    expected_dim = max(dimension_counts, key=lambda dim: (dimension_counts[dim], dim)) if dimension_counts else None
    output: dict[str, list[float]] = {}
    mismatched = 0
    for asset_id, vector, vector_dim in candidates:
        if expected_dim is not None and vector_dim != expected_dim:
            mismatched += 1
            continue
        output[asset_id] = vector
    warnings: list[str] = []
    if unreadable:
        if feature_label == "OpenCLIP":
            warnings.append(f"有 {unreadable} 张图片有向量记录，但 Qdrant 向量点不可读取，已按缺向量跳过。")
        else:
            warnings.append(f"{feature_label} 有 {unreadable} 个向量点不可读取，已按缺失特征处理。")
    if mismatched:
        if feature_label == "OpenCLIP":
            warnings.append(f"有 {mismatched} 张图片的向量维度与当前模型不一致，已跳过。")
        else:
            warnings.append(f"{feature_label} 有 {mismatched} 个向量维度不一致，已按缺失特征处理。")
    return output, warnings


def _weighted_similarity_items(
    assets: list[dict[str, Any]],
    *,
    weights: dict[str, float],
    feature_vectors: dict[str, dict[str, list[float]]],
    temporary_feature_sets: dict[str, dict[str, Any]],
    progress_callback: ImageClusterProgressCallback | None = None,
) -> tuple[list[dict[str, Any]], np.ndarray, list[str]]:
    asset_ids = [str(row["asset_id"]) for row in assets]
    if not asset_ids:
        return [], np.zeros((0, 0), dtype=np.float32), []
    weighted = np.zeros((len(asset_ids), len(asset_ids)), dtype=np.float32)
    pair_weights = np.zeros_like(weighted)
    asset_weights = np.zeros(len(asset_ids), dtype=np.float32)
    warnings: list[str] = []
    active_weights = {feature_id: float(value) for feature_id, value in weights.items() if float(value) > 0}
    if not active_weights:
        active_weights = {"openclip": 1.0}
    total_features = max(1, len(active_weights))
    for feature_index, (feature_id, weight) in enumerate(active_weights.items(), start=1):
        feature_similarity, feature_mask, present_indices, feature_warnings = _feature_similarity_matrix(
            feature_id,
            asset_ids,
            feature_vectors=feature_vectors,
            temporary_feature_sets=temporary_feature_sets,
        )
        _emit_progress(
            progress_callback,
            "clustering_similarity",
            feature_index,
            total_features,
            {"phase_label": "正在计算加权相似度", "feature_id": feature_id},
        )
        warnings.extend(feature_warnings)
        if feature_similarity is None or not present_indices:
            continue
        weighted[feature_mask] += float(weight) * feature_similarity[feature_mask]
        pair_weights[feature_mask] += float(weight)
        for index in present_indices:
            asset_weights[index] += float(weight)
    if not np.any(asset_weights > 0):
        return [], np.zeros((0, 0), dtype=np.float32), [*warnings, "当前范围没有可用于加权聚类的相似度特征。"]
    similarity = np.divide(
        weighted,
        pair_weights,
        out=np.zeros_like(weighted),
        where=pair_weights > 0,
    )
    np.fill_diagonal(similarity, 1.0)
    keep_indices = [index for index, value in enumerate(asset_weights.tolist()) if value > 0]
    items = [{"asset_id": asset_ids[index]} for index in keep_indices]
    filtered_similarity = (
        similarity[np.ix_(keep_indices, keep_indices)]
        if keep_indices
        else np.zeros((0, 0), dtype=np.float32)
    )
    return items, filtered_similarity.astype(np.float32), warnings


def _emit_progress(
    callback: ImageClusterProgressCallback | None,
    phase: str,
    processed: int,
    total: int,
    extra: dict[str, Any] | None = None,
) -> None:
    if callback is None:
        return
    callback(phase, max(0, int(processed)), max(0, int(total)), dict(extra or {}))


def _feature_similarity_matrix(
    feature_id: str,
    asset_ids: list[str],
    *,
    feature_vectors: dict[str, dict[str, list[float]]],
    temporary_feature_sets: dict[str, dict[str, Any]],
) -> tuple[np.ndarray | None, np.ndarray, list[int], list[str]]:
    if feature_id in ("openclip", "dinov2"):
        return _continuous_similarity_matrix(asset_ids, feature_vectors.get(feature_id) or {}, feature_label=feature_id)
    values = {
        asset_id: (temporary_feature_sets.get(asset_id, {}).get("features") or {}).get(feature_id)
        for asset_id in asset_ids
    }
    if feature_id == "near_duplicate_hash":
        return _hash_similarity_matrix(asset_ids, values)
    if feature_id == "exif_time_device":
        return _exif_similarity_matrix(asset_ids, values)
    return _continuous_similarity_matrix(asset_ids, values, feature_label=feature_id)


def _continuous_similarity_matrix(
    asset_ids: list[str],
    values_by_asset: dict[str, Any],
    *,
    feature_label: str,
) -> tuple[np.ndarray | None, np.ndarray, list[int], list[str]]:
    rows: list[tuple[int, list[float], int]] = []
    dimension_counts: dict[int, int] = {}
    for index, asset_id in enumerate(asset_ids):
        raw = values_by_asset.get(asset_id)
        if raw is None or isinstance(raw, (str, bytes, dict)):
            continue
        try:
            vector = [float(value) for value in raw]
        except (TypeError, ValueError):
            continue
        if not vector:
            continue
        dimension_counts[len(vector)] = dimension_counts.get(len(vector), 0) + 1
        rows.append((index, vector, len(vector)))
    if not rows:
        empty = np.zeros((len(asset_ids), len(asset_ids)), dtype=bool)
        return None, empty, [], []
    expected_dim = max(dimension_counts, key=lambda dim: (dimension_counts[dim], dim))
    present = [index for index, _vector, dim in rows if dim == expected_dim]
    skipped = len(rows) - len(present)
    if not present:
        empty = np.zeros((len(asset_ids), len(asset_ids)), dtype=bool)
        return None, empty, [], [f"{feature_label} 特征维度不一致，已跳过。"]
    matrix = _normalized_matrix([vector for _index, vector, dim in rows if dim == expected_dim])
    local_similarity = np.clip(matrix @ matrix.T, -1.0, 1.0)
    similarity = np.zeros((len(asset_ids), len(asset_ids)), dtype=np.float32)
    mask = np.zeros((len(asset_ids), len(asset_ids)), dtype=bool)
    for local_left, global_left in enumerate(present):
        for local_right, global_right in enumerate(present):
            similarity[global_left, global_right] = float(local_similarity[local_left, local_right])
            mask[global_left, global_right] = True
    warnings = [f"{feature_label} 有 {skipped} 个特征维度不一致，已按缺失处理。"] if skipped else []
    return similarity, mask, present, warnings


def _hash_similarity_matrix(
    asset_ids: list[str],
    values_by_asset: dict[str, Any],
) -> tuple[np.ndarray | None, np.ndarray, list[int], list[str]]:
    parsed: dict[int, int] = {}
    for index, asset_id in enumerate(asset_ids):
        value = values_by_asset.get(asset_id)
        if not isinstance(value, str) or len(value.strip()) > 16:
            continue
        try:
            parsed[index] = int(value, 16)
        except ValueError:
            continue
    if not parsed:
        empty = np.zeros((len(asset_ids), len(asset_ids)), dtype=bool)
        return None, empty, [], []
    similarity = np.zeros((len(asset_ids), len(asset_ids)), dtype=np.float32)
    mask = np.zeros((len(asset_ids), len(asset_ids)), dtype=bool)
    present = sorted(parsed)
    for left in present:
        for right in present:
            distance = (parsed[left] ^ parsed[right]).bit_count()
            similarity[left, right] = max(0.0, 1.0 - (distance / 64.0))
            mask[left, right] = True
    return similarity, mask, present, []


def _exif_similarity_matrix(
    asset_ids: list[str],
    values_by_asset: dict[str, Any],
) -> tuple[np.ndarray | None, np.ndarray, list[int], list[str]]:
    present = [index for index, asset_id in enumerate(asset_ids) if isinstance(values_by_asset.get(asset_id), dict)]
    if not present:
        empty = np.zeros((len(asset_ids), len(asset_ids)), dtype=bool)
        return None, empty, [], []
    similarity = np.zeros((len(asset_ids), len(asset_ids)), dtype=np.float32)
    mask = np.zeros((len(asset_ids), len(asset_ids)), dtype=bool)
    for left in present:
        for right in present:
            similarity[left, right] = _exif_similarity(
                values_by_asset.get(asset_ids[left]) or {},
                values_by_asset.get(asset_ids[right]) or {},
            )
            mask[left, right] = True
    return similarity, mask, present, []


def _exif_similarity(left: dict[str, Any], right: dict[str, Any]) -> float:
    score = 0.0
    weight = 0.0
    if left.get("camera_model") and right.get("camera_model"):
        weight += 0.35
        score += 0.35 if str(left.get("camera_model")) == str(right.get("camera_model")) else 0.0
    if left.get("lens_model") and right.get("lens_model"):
        weight += 0.25
        score += 0.25 if str(left.get("lens_model")) == str(right.get("lens_model")) else 0.0
    if left.get("shot_at") and right.get("shot_at"):
        weight += 0.40
        score += 0.40 * _shot_time_similarity(str(left.get("shot_at")), str(right.get("shot_at")))
    return float(score / weight) if weight > 0 else 0.0


def _shot_time_similarity(left: str, right: str) -> float:
    left_date = left[:10]
    right_date = right[:10]
    if left_date and left_date == right_date:
        return 1.0
    if left[:7] and left[:7] == right[:7]:
        return 0.75
    if left[:4] and left[:4] == right[:4]:
        return 0.5
    return 0.0


def _normalized_matrix(vectors: list[list[float]]) -> np.ndarray:
    matrix = np.asarray(vectors, dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.maximum(norms, 1e-12)
