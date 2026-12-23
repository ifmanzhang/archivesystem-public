from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from typing import Any, Callable

import numpy as np

from backend.app.domains.assets.image_cluster_feature_similarity import ImageClusterProgressCallback, _emit_progress
from backend.app.domains.assets.image_cluster_graph import (
    PREVIEW_EDGE_LIMIT,
    PREVIEW_NODE_LIMIT,
    _components_from_edges,
    _threshold_from_nearest,
)


LARGE_SCOPE_BLOCK_SIZE = 256
LARGE_SCOPE_LANDMARK_LIMIT = 256
LARGE_SCOPE_HIGH_PRECISION_LANDMARK_LIMIT = 512
LARGE_SCOPE_PROJECTION_DIM = 24
LARGE_SCOPE_LAYOUT_NEIGHBORS = 4
LARGE_SCOPE_RANDOM_SEED = 42

LargeScopeLayoutCallback = Callable[[np.ndarray], tuple[list[tuple[float, float, float]], str, list[str]]]


@dataclass(frozen=True)
class LargeScopeClusterResult:
    items: list[dict[str, Any]]
    clusters: list[dict[str, Any]]
    singletons: list[str]
    coordinates: list[tuple[float, float, float]]
    layout_method: str
    warnings: list[str]
    landmark_count: int


def build_large_scope_cluster_result(
    assets: list[dict[str, Any]],
    *,
    weights: dict[str, float],
    feature_vectors: dict[str, dict[str, Any]],
    temporary_feature_sets: dict[str, dict[str, Any]],
    tightness: str,
    exact_limit: int,
    large_scope_policy: str,
    layout_coordinates: LargeScopeLayoutCallback,
    progress_callback: ImageClusterProgressCallback | None = None,
) -> LargeScopeClusterResult:
    """Build a bounded-memory approximation for a scope above ``exact_limit``.

    The exact pipeline intentionally owns all pairwise matrices. This pipeline
    never calls it: features are compressed into a small deterministic space,
    comparisons are made against a capped landmark set in row blocks, and only
    the landmark-to-landmark matrix is sent to UMAP/MDS.
    """

    items, vectors, feature_warnings = _compact_feature_space(
        assets,
        weights=weights,
        feature_vectors=feature_vectors,
        temporary_feature_sets=temporary_feature_sets,
        progress_callback=progress_callback,
    )
    size = len(items)
    high_precision = large_scope_policy == "full"
    profile_name = "high_precision_blocked" if high_precision else "degraded_landmark"
    landmark_limit = LARGE_SCOPE_HIGH_PRECISION_LANDMARK_LIMIT if high_precision else LARGE_SCOPE_LANDMARK_LIMIT
    landmark_density = 8.0 if high_precision else 4.0
    mode_label = "高精度分块" if high_precision else "确定性 landmark 分块近似"
    safety_warning = (
        f"当前范围 {len(assets)} 张图片超过精确阈值 {max(0, int(exact_limit))}；已启用{mode_label}"
        f"（landmark 上限 {landmark_limit}），未构建全量 N×N 相似度或距离矩阵。"
    )
    warnings = [*feature_warnings, safety_warning]

    if size <= 0:
        _emit_small_scope_progress(
            progress_callback,
            size,
            exact_limit=exact_limit,
            landmark_count=0,
            large_scope_policy=large_scope_policy,
            profile_name=profile_name,
        )
        return LargeScopeClusterResult([], [], [], [], "landmark_empty", warnings, 0)
    if size == 1:
        _emit_small_scope_progress(
            progress_callback,
            size,
            exact_limit=exact_limit,
            landmark_count=1,
            large_scope_policy=large_scope_policy,
            profile_name=profile_name,
        )
        return LargeScopeClusterResult(
            items,
            [],
            [str(items[0]["asset_id"])],
            [(0.5, 0.5, 0.5)],
            "landmark_single",
            warnings,
            1,
        )
    if size == 2:
        _emit_small_scope_progress(
            progress_callback,
            size,
            exact_limit=exact_limit,
            landmark_count=1,
            large_scope_policy=large_scope_policy,
            profile_name=profile_name,
        )
        return _two_item_result(items, vectors, tightness=tightness, warnings=warnings)

    landmark_indices = _landmark_indices(size, limit=landmark_limit, density=landmark_density)
    landmark_vectors = vectors[landmark_indices]
    landmark_similarity = np.clip(landmark_vectors @ landmark_vectors.T, -1.0, 1.0).astype(np.float32)
    np.fill_diagonal(landmark_similarity, 1.0)

    _emit_progress(
        progress_callback,
        "clustering_approx",
        0,
        size,
        {
            "phase_label": "正在分块匹配大范围 landmark",
            "algorithm_mode": "approx",
            "exact_limit": max(0, int(exact_limit)),
            "landmark_count": len(landmark_indices),
            "landmark_limit": landmark_limit,
            "block_size": LARGE_SCOPE_BLOCK_SIZE,
            "large_scope_policy": large_scope_policy,
            "approximation_profile": profile_name,
        },
    )

    nearest_landmark, nearest_similarity, projection_landmarks, projection_similarities = _nearest_landmarks(
        vectors,
        landmark_vectors,
        landmark_indices,
        progress_metadata={
            "landmark_limit": landmark_limit,
            "large_scope_policy": large_scope_policy,
            "approximation_profile": profile_name,
        },
        progress_callback=progress_callback,
    )
    threshold = _threshold_from_nearest(nearest_similarity, tightness)
    landmark_components = _landmark_components(landmark_similarity, threshold)
    components, singletons, assigned_anchor = _assign_components(
        items,
        landmark_indices,
        landmark_components,
        nearest_landmark,
        nearest_similarity,
        threshold,
    )
    clusters = _cluster_summaries(items, vectors, landmark_indices, components, assigned_anchor)

    _emit_progress(
        progress_callback,
        "map_layout",
        0,
        size,
        {
            "phase_label": "正在生成 landmark 三维聚类空间",
            "algorithm_mode": "approx",
            "landmark_count": len(landmark_indices),
            "landmark_limit": landmark_limit,
            "large_scope_policy": large_scope_policy,
            "approximation_profile": profile_name,
        },
    )
    landmark_coordinates, landmark_method, layout_warnings = layout_coordinates(landmark_similarity)
    safe_landmark_coordinates, coordinate_warning = _safe_landmark_coordinates(
        landmark_coordinates,
        expected_count=len(landmark_indices),
    )
    if coordinate_warning:
        layout_warnings = [*layout_warnings, coordinate_warning]
    coordinates = _project_coordinates(
        size,
        landmark_indices,
        safe_landmark_coordinates,
        projection_landmarks,
        projection_similarities,
    )
    _emit_progress(
        progress_callback,
        "map_layout",
        size,
        size,
        {
            "phase_label": "正在生成 landmark 三维聚类空间",
            "algorithm_mode": "approx",
            "landmark_count": len(landmark_indices),
            "landmark_limit": landmark_limit,
            "large_scope_policy": large_scope_policy,
            "approximation_profile": profile_name,
        },
    )
    warnings.extend(layout_warnings)
    warnings.append(
        f"三维布局仅对 {len(landmark_indices)} 个 landmark 执行 {landmark_method}，"
        f"其余 {size - len(landmark_indices)} 个点按最多 {projection_landmarks.shape[1]} 个近邻分块投影。"
    )
    return LargeScopeClusterResult(
        items=items,
        clusters=clusters,
        singletons=singletons,
        coordinates=coordinates,
        layout_method=f"landmark_{landmark_method}",
        warnings=warnings,
        landmark_count=len(landmark_indices),
    )


def _compact_feature_space(
    assets: list[dict[str, Any]],
    *,
    weights: dict[str, float],
    feature_vectors: dict[str, dict[str, Any]],
    temporary_feature_sets: dict[str, dict[str, Any]],
    progress_callback: ImageClusterProgressCallback | None,
) -> tuple[list[dict[str, Any]], np.ndarray, list[str]]:
    asset_ids = [str(asset["asset_id"]) for asset in assets]
    active_weights = {str(feature_id): float(weight) for feature_id, weight in weights.items() if float(weight) > 0}
    if not active_weights:
        active_weights = {"openclip": 1.0}

    blocks: list[np.ndarray] = []
    present_any = np.zeros(len(asset_ids), dtype=bool)
    warnings: list[str] = []
    feature_total = max(1, len(active_weights))
    for feature_index, (feature_id, weight) in enumerate(active_weights.items(), start=1):
        if feature_id == "near_duplicate_hash":
            values = _temporary_feature_values(asset_ids, temporary_feature_sets, feature_id)
            block, present = _hash_feature_block(asset_ids, values)
            feature_warnings: list[str] = []
        elif feature_id == "exif_time_device":
            values = _temporary_feature_values(asset_ids, temporary_feature_sets, feature_id)
            block, present = _exif_feature_block(asset_ids, values)
            feature_warnings = []
        else:
            values = (
                feature_vectors.get(feature_id) or {}
                if feature_id in {"openclip", "dinov2"}
                else _temporary_feature_values(asset_ids, temporary_feature_sets, feature_id)
            )
            block, present, feature_warnings = _continuous_feature_block(asset_ids, values, feature_id=feature_id)
        warnings.extend(feature_warnings)
        if block is not None and np.any(present):
            blocks.append(block * math.sqrt(weight))
            present_any |= present
        _emit_progress(
            progress_callback,
            "clustering_similarity",
            feature_index,
            feature_total,
            {
                "phase_label": "正在准备大范围近似特征",
                "feature_id": feature_id,
                "algorithm_mode": "approx",
            },
        )

    keep_indices = np.flatnonzero(present_any)
    if not blocks or keep_indices.size <= 0:
        return [], np.zeros((0, 0), dtype=np.float32), [*warnings, "当前范围没有可用于大范围近似聚类的特征。"]
    compact = np.empty((len(keep_indices), sum(block.shape[1] for block in blocks)), dtype=np.float32)
    column = 0
    for block in blocks:
        next_column = column + block.shape[1]
        compact[:, column:next_column] = block[keep_indices]
        column = next_column
    compact = _normalize_rows(compact)
    items = [{"asset_id": asset_ids[int(index)]} for index in keep_indices]
    return items, compact, warnings


def _continuous_feature_block(
    asset_ids: list[str],
    values_by_asset: dict[str, Any],
    *,
    feature_id: str,
) -> tuple[np.ndarray | None, np.ndarray, list[str]]:
    rows: list[tuple[int, Any, int]] = []
    dimension_counts: dict[int, int] = {}
    for index, asset_id in enumerate(asset_ids):
        raw = values_by_asset.get(asset_id)
        if raw is None or isinstance(raw, (str, bytes, dict)):
            continue
        try:
            dimension = len(raw)
            valid = dimension > 0 and all(math.isfinite(float(value)) for value in raw)
        except (TypeError, ValueError, OverflowError):
            continue
        if not valid:
            continue
        dimension_counts[dimension] = dimension_counts.get(dimension, 0) + 1
        rows.append((index, raw, dimension))
    present = np.zeros(len(asset_ids), dtype=bool)
    if not rows:
        return None, present, []

    expected_dim = max(dimension_counts, key=lambda dimension: (dimension_counts[dimension], dimension))
    projected_dim = min(expected_dim, LARGE_SCOPE_PROJECTION_DIM)
    block = np.zeros((len(asset_ids), projected_dim), dtype=np.float32)
    compatible = [(index, vector) for index, vector, dimension in rows if dimension == expected_dim]
    projection = _projection_matrix(feature_id, expected_dim, projected_dim) if expected_dim > projected_dim else None
    for start in range(0, len(compatible), LARGE_SCOPE_BLOCK_SIZE):
        batch = compatible[start : start + LARGE_SCOPE_BLOCK_SIZE]
        matrix = _normalize_rows(np.asarray([vector for _index, vector in batch], dtype=np.float32))
        if projection is not None:
            matrix = _normalize_rows(matrix @ projection)
        indices = [index for index, _vector in batch]
        block[indices] = matrix
        present[indices] = True
    skipped = len(rows) - len(compatible)
    warnings = [f"{feature_id} 有 {skipped} 个特征维度不一致，已在大范围近似中跳过。"] if skipped else []
    return block, present, warnings


def _hash_feature_block(asset_ids: list[str], values_by_asset: dict[str, Any]) -> tuple[np.ndarray | None, np.ndarray]:
    present = np.zeros(len(asset_ids), dtype=bool)
    parsed: list[tuple[int, int]] = []
    for index, asset_id in enumerate(asset_ids):
        raw = values_by_asset.get(asset_id)
        if not isinstance(raw, str) or len(raw.strip()) > 16:
            continue
        try:
            parsed.append((index, int(raw, 16)))
        except ValueError:
            continue
    if not parsed:
        return None, present

    projection = _projection_matrix("near_duplicate_hash", 65, LARGE_SCOPE_PROJECTION_DIM)
    block = np.zeros((len(asset_ids), LARGE_SCOPE_PROJECTION_DIM), dtype=np.float32)
    for start in range(0, len(parsed), LARGE_SCOPE_BLOCK_SIZE):
        batch = parsed[start : start + LARGE_SCOPE_BLOCK_SIZE]
        raw = np.empty((len(batch), 65), dtype=np.float32)
        for local_index, (_global_index, value) in enumerate(batch):
            raw[local_index, :64] = [1.0 if value & (1 << bit) else -1.0 for bit in range(64)]
            raw[local_index, 64] = math.sqrt(64.0)
        projected = _normalize_rows(_normalize_rows(raw) @ projection)
        indices = [index for index, _value in batch]
        block[indices] = projected
        present[indices] = True
    return block, present


def _exif_feature_block(asset_ids: list[str], values_by_asset: dict[str, Any]) -> tuple[np.ndarray | None, np.ndarray]:
    block = np.zeros((len(asset_ids), LARGE_SCOPE_PROJECTION_DIM), dtype=np.float32)
    present = np.zeros(len(asset_ids), dtype=bool)
    segments = {
        "camera_model": (0, 5, 0.35),
        "lens_model": (5, 10, 0.25),
        "year": (10, 14, 0.20),
        "month": (14, 19, 0.10),
        "day": (19, 24, 0.10),
    }
    for index, asset_id in enumerate(asset_ids):
        value = values_by_asset.get(asset_id)
        if not isinstance(value, dict):
            continue
        tokens = {
            "camera_model": str(value.get("camera_model") or "").strip(),
            "lens_model": str(value.get("lens_model") or "").strip(),
        }
        shot_at = str(value.get("shot_at") or "").strip()
        tokens.update({"year": shot_at[:4], "month": shot_at[:7], "day": shot_at[:10]})
        for token_type, token in tokens.items():
            if not token:
                continue
            start, end, weight = segments[token_type]
            bucket = _stable_bucket(f"{token_type}:{token}", end - start)
            block[index, start + bucket] += math.sqrt(weight)
        if np.any(block[index]):
            present[index] = True
    if not np.any(present):
        return None, present
    block[present] = _normalize_rows(block[present])
    return block, present


def _temporary_feature_values(
    asset_ids: list[str],
    temporary_feature_sets: dict[str, dict[str, Any]],
    feature_id: str,
) -> dict[str, Any]:
    return {
        asset_id: (temporary_feature_sets.get(asset_id, {}).get("features") or {}).get(feature_id)
        for asset_id in asset_ids
    }


def _projection_matrix(feature_id: str, input_dim: int, output_dim: int) -> np.ndarray:
    digest = hashlib.sha256(f"{LARGE_SCOPE_RANDOM_SEED}:{feature_id}".encode("utf-8")).digest()
    seed = int.from_bytes(digest[:8], "little", signed=False)
    generator = np.random.default_rng(seed)
    return (generator.standard_normal((input_dim, output_dim)) / math.sqrt(max(1, output_dim))).astype(np.float32)


def project_large_scope_vector_batch(vectors: list[Any], *, feature_id: str) -> np.ndarray:
    """Immediately compress one retrieved vector batch to the bounded feature width."""

    if not vectors:
        return np.zeros((0, 0), dtype=np.float32)
    matrix = _normalize_rows(np.asarray(vectors, dtype=np.float32))
    input_dim = int(matrix.shape[1])
    output_dim = min(input_dim, LARGE_SCOPE_PROJECTION_DIM)
    if input_dim > output_dim:
        matrix = _normalize_rows(matrix @ _projection_matrix(feature_id, input_dim, output_dim))
    return matrix.astype(np.float32, copy=False)


def _normalize_rows(matrix: np.ndarray) -> np.ndarray:
    output = np.nan_to_num(np.asarray(matrix, dtype=np.float32), nan=0.0, posinf=0.0, neginf=0.0)
    norms = np.linalg.norm(output, axis=1, keepdims=True)
    return output / np.maximum(norms, 1e-12)


def _landmark_indices(size: int, *, limit: int, density: float) -> np.ndarray:
    count = min(
        max(2, int(limit)),
        max(2, int(math.ceil(math.sqrt(size) * max(1.0, float(density))))),
        size - 1,
    )
    return np.linspace(0, size - 1, num=count, dtype=np.int64)


def _nearest_landmarks(
    vectors: np.ndarray,
    landmark_vectors: np.ndarray,
    landmark_indices: np.ndarray,
    *,
    progress_metadata: dict[str, Any],
    progress_callback: ImageClusterProgressCallback | None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    size = len(vectors)
    landmark_count = len(landmark_vectors)
    neighbor_count = min(LARGE_SCOPE_LAYOUT_NEIGHBORS, landmark_count)
    nearest_landmark = np.empty(size, dtype=np.int32)
    nearest_similarity = np.empty(size, dtype=np.float32)
    projection_landmarks = np.empty((size, neighbor_count), dtype=np.int32)
    projection_similarities = np.empty((size, neighbor_count), dtype=np.float32)
    landmark_column_by_index = {int(global_index): column for column, global_index in enumerate(landmark_indices.tolist())}

    for start in range(0, size, LARGE_SCOPE_BLOCK_SIZE):
        end = min(start + LARGE_SCOPE_BLOCK_SIZE, size)
        scores = np.clip(vectors[start:end] @ landmark_vectors.T, -1.0, 1.0).astype(np.float32)
        candidate_columns = np.argpartition(scores, landmark_count - neighbor_count, axis=1)[:, -neighbor_count:]
        candidate_scores = np.take_along_axis(scores, candidate_columns, axis=1)
        order = np.argsort(candidate_scores, axis=1)[:, ::-1]
        projection_landmarks[start:end] = np.take_along_axis(candidate_columns, order, axis=1)
        projection_similarities[start:end] = np.take_along_axis(candidate_scores, order, axis=1)

        threshold_scores = scores.copy()
        for local_index, global_index in enumerate(range(start, end)):
            landmark_column = landmark_column_by_index.get(global_index)
            if landmark_column is not None:
                threshold_scores[local_index, landmark_column] = -1.0
        local_nearest = np.argmax(threshold_scores, axis=1)
        nearest_landmark[start:end] = local_nearest.astype(np.int32)
        nearest_similarity[start:end] = threshold_scores[np.arange(end - start), local_nearest]
        _emit_progress(
            progress_callback,
            "clustering_approx",
            end,
            size,
            {
                "phase_label": "正在分块匹配大范围 landmark",
                "algorithm_mode": "approx",
                "landmark_count": landmark_count,
                "block_size": LARGE_SCOPE_BLOCK_SIZE,
                **progress_metadata,
            },
        )
    return nearest_landmark, nearest_similarity, projection_landmarks, projection_similarities


def _landmark_components(landmark_similarity: np.ndarray, threshold: float) -> list[list[int]]:
    edges: dict[tuple[int, int], float] = {}
    for left in range(len(landmark_similarity)):
        for right in range(left + 1, len(landmark_similarity)):
            score = float(landmark_similarity[left, right])
            if score >= threshold:
                edges[(left, right)] = score
    return _components_from_edges(len(landmark_similarity), edges)


def _assign_components(
    items: list[dict[str, Any]],
    landmark_indices: np.ndarray,
    landmark_components: list[list[int]],
    nearest_landmark: np.ndarray,
    nearest_similarity: np.ndarray,
    threshold: float,
) -> tuple[list[list[int]], list[str], np.ndarray]:
    component_by_landmark: dict[int, int] = {}
    for component_index, component in enumerate(landmark_components):
        for landmark_column in component:
            component_by_landmark[landmark_column] = component_index
    landmark_column_by_index = {int(global_index): column for column, global_index in enumerate(landmark_indices.tolist())}
    grouped: list[list[int]] = [[] for _component in landmark_components]
    singletons: list[str] = []
    assigned_anchor = nearest_landmark.copy()
    for item_index, item in enumerate(items):
        own_landmark = landmark_column_by_index.get(item_index)
        if own_landmark is not None:
            anchor = own_landmark
        elif float(nearest_similarity[item_index]) >= threshold:
            anchor = int(nearest_landmark[item_index])
        else:
            singletons.append(str(item["asset_id"]))
            continue
        assigned_anchor[item_index] = anchor
        grouped[component_by_landmark[anchor]].append(item_index)

    components: list[list[int]] = []
    for members in grouped:
        if len(members) >= 2:
            components.append(members)
        elif members:
            singletons.append(str(items[members[0]]["asset_id"]))
    return components, singletons, assigned_anchor


def _cluster_summaries(
    items: list[dict[str, Any]],
    vectors: np.ndarray,
    landmark_indices: np.ndarray,
    components: list[list[int]],
    assigned_anchor: np.ndarray,
) -> list[dict[str, Any]]:
    clusters: list[dict[str, Any]] = []
    for cluster_number, component in enumerate(sorted(components, key=lambda value: (-len(value), min(value))), start=1):
        component_set = set(component)
        anchor_counts: dict[int, int] = {}
        for item_index in component:
            anchor = int(assigned_anchor[item_index])
            anchor_counts[anchor] = anchor_counts.get(anchor, 0) + 1
        candidate_anchors = [anchor for anchor in anchor_counts if int(landmark_indices[anchor]) in component_set]
        representative_anchor = max(candidate_anchors, key=lambda anchor: (anchor_counts[anchor], -int(landmark_indices[anchor])))
        representative = int(landmark_indices[representative_anchor])
        scores = np.clip(vectors[component] @ vectors[representative], -1.0, 1.0)
        score_by_index = {item_index: float(score) for item_index, score in zip(component, scores.tolist(), strict=True)}
        ordered_members = [
            representative,
            *sorted(
                (item_index for item_index in component if item_index != representative),
                key=lambda item_index: (-score_by_index[item_index], item_index),
            ),
        ]
        preview_members = ordered_members[:PREVIEW_NODE_LIMIT]
        representative_id = str(items[representative]["asset_id"])
        preview_edges = [
            {
                "source_asset_id": representative_id,
                "target_asset_id": str(items[item_index]["asset_id"]),
                "similarity": round(score_by_index[item_index], 6),
            }
            for item_index in ordered_members[1 : PREVIEW_EDGE_LIMIT + 1]
        ]
        non_representative_scores = [score_by_index[item_index] for item_index in component if item_index != representative]
        clusters.append(
            {
                "cluster_id": f"cluster-{cluster_number}",
                "label": f"簇 {cluster_number}",
                "size": len(component),
                "representative_asset_id": representative_id,
                "average_similarity": round(float(np.mean(non_representative_scores)), 6) if non_representative_scores else None,
                "max_similarity": round(float(max(non_representative_scores)), 6) if non_representative_scores else None,
                "members": [str(items[item_index]["asset_id"]) for item_index in ordered_members],
                "preview_node_asset_ids": [str(items[item_index]["asset_id"]) for item_index in preview_members],
                "similarity_to_representative": {
                    str(items[item_index]["asset_id"]): round(score_by_index[item_index], 6)
                    for item_index in ordered_members
                },
                "preview_edges": preview_edges,
                "edge_count": max(0, len(component) - 1),
            }
        )
    return clusters


def _safe_landmark_coordinates(
    coordinates: list[tuple[float, float, float]],
    *,
    expected_count: int,
) -> tuple[np.ndarray, str | None]:
    matrix = np.asarray(coordinates, dtype=np.float32)
    if matrix.shape != (expected_count, 3) or not np.all(np.isfinite(matrix)):
        return _deterministic_landmark_coordinates(expected_count), "landmark 布局坐标无效，已使用确定性三维备用布局。"
    return np.clip(matrix, 0.0, 1.0), None


def _deterministic_landmark_coordinates(size: int) -> np.ndarray:
    if size <= 0:
        return np.zeros((0, 3), dtype=np.float32)
    index = np.arange(size, dtype=np.float32)
    angle = index * np.float32(math.pi * (3.0 - math.sqrt(5.0)))
    radius = 0.42 * np.sqrt((index + 0.5) / max(size, 1))
    coordinates = np.column_stack(
        (
            0.5 + radius * np.cos(angle),
            0.5 + radius * np.sin(angle),
            (index + 0.5) / max(size, 1),
        )
    )
    return np.clip(coordinates, 0.0, 1.0).astype(np.float32)


def _project_coordinates(
    size: int,
    landmark_indices: np.ndarray,
    landmark_coordinates: np.ndarray,
    projection_landmarks: np.ndarray,
    projection_similarities: np.ndarray,
) -> list[tuple[float, float, float]]:
    weights = np.square(np.clip((projection_similarities + 1.0) * 0.5, 0.0, 1.0)).astype(np.float32)
    selected = landmark_coordinates[projection_landmarks]
    totals = np.sum(weights, axis=1, keepdims=True)
    coordinates = np.divide(
        np.sum(selected * weights[:, :, None], axis=1),
        np.maximum(totals, 1e-12),
    )
    coordinates[totals[:, 0] <= 1e-12] = 0.5
    for landmark_column, item_index in enumerate(landmark_indices.tolist()):
        coordinates[int(item_index)] = landmark_coordinates[landmark_column]
    coordinates = np.clip(np.nan_to_num(coordinates, nan=0.5, posinf=1.0, neginf=0.0), 0.0, 1.0)
    if coordinates.shape != (size, 3):
        raise RuntimeError(f"large-scope coordinates have unexpected shape {coordinates.shape}")
    return [(float(row[0]), float(row[1]), float(row[2])) for row in coordinates]


def _two_item_result(
    items: list[dict[str, Any]],
    vectors: np.ndarray,
    *,
    tightness: str,
    warnings: list[str],
) -> LargeScopeClusterResult:
    score = float(np.clip(vectors[0] @ vectors[1], -1.0, 1.0))
    threshold = _threshold_from_nearest(np.asarray([score, score], dtype=np.float32), tightness)
    if score >= threshold:
        representative_id = str(items[0]["asset_id"])
        other_id = str(items[1]["asset_id"])
        clusters = [
            {
                "cluster_id": "cluster-1",
                "label": "簇 1",
                "size": 2,
                "representative_asset_id": representative_id,
                "average_similarity": round(score, 6),
                "max_similarity": round(score, 6),
                "members": [representative_id, other_id],
                "preview_node_asset_ids": [representative_id, other_id],
                "similarity_to_representative": {representative_id: 1.0, other_id: round(score, 6)},
                "preview_edges": [
                    {"source_asset_id": representative_id, "target_asset_id": other_id, "similarity": round(score, 6)}
                ],
                "edge_count": 1,
            }
        ]
        singletons: list[str] = []
    else:
        clusters = []
        singletons = [str(item["asset_id"]) for item in items]
    warnings.append("可用特征仅覆盖 2 个点；已使用常量内存的确定性两点布局。")
    return LargeScopeClusterResult(
        items,
        clusters,
        singletons,
        [(0.25, 0.5, 0.5), (0.75, 0.5, 0.5)],
        "landmark_two_point",
        warnings,
        1,
    )


def _stable_bucket(value: str, bucket_count: int) -> int:
    digest = hashlib.sha256(value.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "little", signed=False) % max(1, bucket_count)


def _emit_small_scope_progress(
    progress_callback: ImageClusterProgressCallback | None,
    size: int,
    *,
    exact_limit: int,
    landmark_count: int,
    large_scope_policy: str,
    profile_name: str,
) -> None:
    _emit_progress(
        progress_callback,
        "clustering_approx",
        size,
        size,
        {
            "phase_label": "大范围安全路径中的可用特征点较少",
            "algorithm_mode": "approx",
            "exact_limit": max(0, int(exact_limit)),
            "landmark_count": landmark_count,
            "block_size": LARGE_SCOPE_BLOCK_SIZE,
            "large_scope_policy": large_scope_policy,
            "approximation_profile": profile_name,
        },
    )
    _emit_progress(
        progress_callback,
        "map_layout",
        size,
        size,
        {
            "phase_label": "已生成确定性三维聚类空间",
            "algorithm_mode": "approx",
            "landmark_count": landmark_count,
            "large_scope_policy": large_scope_policy,
            "approximation_profile": profile_name,
        },
    )


__all__ = [
    "LARGE_SCOPE_BLOCK_SIZE",
    "LARGE_SCOPE_HIGH_PRECISION_LANDMARK_LIMIT",
    "LARGE_SCOPE_LANDMARK_LIMIT",
    "LargeScopeClusterResult",
    "build_large_scope_cluster_result",
    "project_large_scope_vector_batch",
]
