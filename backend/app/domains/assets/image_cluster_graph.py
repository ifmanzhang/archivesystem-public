from __future__ import annotations

from typing import Any

import numpy as np


PREVIEW_NODE_LIMIT = 12
PREVIEW_EDGE_LIMIT = 24


def _exact_cluster_items(
    items: list[dict[str, Any]],
    similarity: np.ndarray,
    tightness: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    try:
        from scipy.cluster.hierarchy import fcluster, linkage
    except ImportError as exc:
        raise RuntimeError("当前 Python 环境缺少 SciPy，无法运行精确层次聚类；请安装 scipy>=1.14,<2 后重新分析。") from exc

    threshold = _similarity_threshold(similarity, tightness)
    distances = _condensed_distances_from_similarity(similarity)
    distances = np.nan_to_num(distances, nan=1.0, posinf=1.0, neginf=1.0)
    labels = fcluster(linkage(distances, method="average"), t=1.0 - threshold, criterion="distance")
    components = _components_from_labels(labels)
    edge_lookup = _edges_from_similarity(similarity, threshold)
    return _summaries_from_components(items, similarity, components, edge_lookup)


def _approx_cluster_items(
    items: list[dict[str, Any]],
    similarity: np.ndarray,
    tightness: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    threshold = _similarity_threshold(similarity, tightness)
    top_k = {"strict": 8, "standard": 12, "loose": 20}.get(tightness, 12)
    edge_lookup = _top_k_edges_from_similarity(similarity, threshold, top_k=top_k)
    components = _components_from_edges(len(items), edge_lookup)
    components = _split_large_components(components, edge_lookup, stricter_threshold=min(threshold + 0.04, 0.98))
    return _summaries_from_components(items, similarity, components, edge_lookup)


def _condensed_distances_from_similarity(similarity: np.ndarray) -> np.ndarray:
    if similarity.shape[0] < 2:
        return np.asarray([], dtype=np.float32)
    indices = np.triu_indices(similarity.shape[0], k=1)
    return np.clip(1.0 - similarity[indices], 0.0, 2.0).astype(np.float32)


def _similarity_threshold(similarity: np.ndarray, tightness: str) -> float:
    if similarity.shape[0] < 2:
        return 1.0
    working = similarity.copy()
    np.fill_diagonal(working, -1.0)
    return _threshold_from_nearest(np.max(working, axis=1), tightness)


def _threshold_from_nearest(nearest: np.ndarray, tightness: str) -> float:
    base = float(np.percentile(nearest, 75)) if nearest.size else 0.88
    base = min(max(base, 0.82), 0.92)
    if tightness == "strict":
        return min(base + 0.04, 0.96)
    if tightness == "loose":
        return max(base - 0.04, 0.76)
    return base


def _nearest_similarities(vectors: np.ndarray) -> np.ndarray:
    nearest: list[float] = []
    for start in range(0, len(vectors), 256):
        end = min(start + 256, len(vectors))
        scores = vectors[start:end] @ vectors.T
        for row_index in range(start, end):
            scores[row_index - start, row_index] = -1.0
        nearest.extend(np.max(scores, axis=1).tolist())
    return np.asarray(nearest, dtype=np.float32)


def _top_k_edges(vectors: np.ndarray, threshold: float, *, top_k: int) -> dict[tuple[int, int], float]:
    edges: dict[tuple[int, int], float] = {}
    if len(vectors) < 2:
        return edges
    safe_k = min(max(1, top_k), len(vectors) - 1)
    for start in range(0, len(vectors), 256):
        end = min(start + 256, len(vectors))
        scores = vectors[start:end] @ vectors.T
        for local_index, row_index in enumerate(range(start, end)):
            scores[local_index, row_index] = -1.0
            candidate_indices = np.argpartition(scores[local_index], -safe_k)[-safe_k:]
            for other_index in candidate_indices:
                score = float(scores[local_index, other_index])
                if score < threshold:
                    continue
                key = tuple(sorted((row_index, int(other_index))))
                edges[key] = max(score, edges.get(key, -1.0))
    return edges


def _top_k_edges_from_similarity(similarity: np.ndarray, threshold: float, *, top_k: int) -> dict[tuple[int, int], float]:
    edges: dict[tuple[int, int], float] = {}
    if similarity.shape[0] < 2:
        return edges
    safe_k = min(max(1, top_k), similarity.shape[0] - 1)
    working = similarity.copy()
    np.fill_diagonal(working, -1.0)
    for row_index in range(working.shape[0]):
        candidate_indices = np.argpartition(working[row_index], -safe_k)[-safe_k:]
        for other_index in candidate_indices:
            score = float(working[row_index, other_index])
            if score < threshold:
                continue
            key = tuple(sorted((row_index, int(other_index))))
            edges[key] = max(score, edges.get(key, -1.0))
    return edges


def _edges_from_similarity(similarity: np.ndarray, threshold: float) -> dict[tuple[int, int], float]:
    edges: dict[tuple[int, int], float] = {}
    for left in range(similarity.shape[0]):
        for right in range(left + 1, similarity.shape[0]):
            score = float(similarity[left, right])
            if score >= threshold:
                edges[(left, right)] = score
    return edges


def _components_from_labels(labels: np.ndarray) -> list[list[int]]:
    grouped: dict[int, list[int]] = {}
    for index, label in enumerate(labels.tolist()):
        grouped.setdefault(int(label), []).append(index)
    return list(grouped.values())


def _components_from_edges(size: int, edges: dict[tuple[int, int], float]) -> list[list[int]]:
    parent = list(range(size))

    def find(value: int) -> int:
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    def union(left: int, right: int) -> None:
        left_root = find(left)
        right_root = find(right)
        if left_root != right_root:
            parent[right_root] = left_root

    for left, right in edges:
        union(left, right)
    grouped: dict[int, list[int]] = {}
    for index in range(size):
        grouped.setdefault(find(index), []).append(index)
    return list(grouped.values())


def _split_large_components(
    components: list[list[int]],
    edge_lookup: dict[tuple[int, int], float],
    *,
    stricter_threshold: float,
) -> list[list[int]]:
    output: list[list[int]] = []
    for component in components:
        if len(component) <= 500:
            output.append(component)
            continue
        local_index = {global_index: index for index, global_index in enumerate(component)}
        local_edges: dict[tuple[int, int], float] = {}
        for (left, right), score in edge_lookup.items():
            if score < stricter_threshold or left not in local_index or right not in local_index:
                continue
            local_edges[(local_index[left], local_index[right])] = score
        for local_component in _components_from_edges(len(component), local_edges):
            output.append([component[index] for index in local_component])
    return output


def _summaries_from_components(
    items: list[dict[str, Any]],
    similarity: np.ndarray,
    components: list[list[int]],
    edge_lookup: dict[tuple[int, int], float],
) -> tuple[list[dict[str, Any]], list[str]]:
    clusters: list[dict[str, Any]] = []
    singletons: list[str] = []
    cluster_number = 1
    for component in sorted(components, key=lambda item: (-len(item), min(item))):
        if len(component) < 2:
            singletons.extend(items[index]["asset_id"] for index in component)
            continue
        representative = _representative_index(component, edge_lookup)
        member_scores = {
            index: float(similarity[representative, index])
            for index in component
            if index != representative
        }
        component_set = set(component)
        component_edges = [
            {
                "source_asset_id": items[left]["asset_id"],
                "target_asset_id": items[right]["asset_id"],
                "similarity": round(float(score), 6),
            }
            for (left, right), score in edge_lookup.items()
            if left in component_set and right in component_set
        ]
        component_edges.sort(key=lambda edge: float(edge["similarity"]), reverse=True)
        ordered_members = [representative, *[index for index, _score in sorted(member_scores.items(), key=lambda item: item[1], reverse=True)]]
        preview_members = ordered_members[:PREVIEW_NODE_LIMIT]
        scores = [float(edge["similarity"]) for edge in component_edges]
        clusters.append(
            {
                "cluster_id": f"cluster-{cluster_number}",
                "label": f"簇 {cluster_number}",
                "size": len(component),
                "representative_asset_id": items[representative]["asset_id"],
                "average_similarity": round(float(np.mean(scores)), 6) if scores else None,
                "max_similarity": round(float(max(scores)), 6) if scores else None,
                "members": [items[index]["asset_id"] for index in ordered_members],
                "preview_node_asset_ids": [items[index]["asset_id"] for index in preview_members],
                "similarity_to_representative": {
                    items[index]["asset_id"]: round(float(member_scores.get(index, 1.0)), 6)
                    for index in ordered_members
                },
                "preview_edges": component_edges[:PREVIEW_EDGE_LIMIT],
                "edge_count": len(component_edges),
            }
        )
        cluster_number += 1
    return clusters, singletons


def _representative_index(component: list[int], edge_lookup: dict[tuple[int, int], float]) -> int:
    weighted_degree = {index: 0.0 for index in component}
    for (left, right), score in edge_lookup.items():
        if left in weighted_degree and right in weighted_degree:
            weighted_degree[left] += score
            weighted_degree[right] += score
    return max(component, key=lambda index: (weighted_degree.get(index, 0.0), -index))
