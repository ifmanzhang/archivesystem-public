from __future__ import annotations

from typing import Any, Callable

import numpy as np


ImageClusterLayoutCallback = Callable[[np.ndarray], tuple[list[tuple[float, float, float]], str, list[str]]]


def build_image_cluster_map_result(
    items: list[dict[str, Any]],
    similarity: np.ndarray,
    *,
    clusters: list[dict[str, Any]],
    singletons: list[str],
    layout_coordinates: ImageClusterLayoutCallback,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    coordinates, method, warnings = layout_coordinates(similarity)
    return build_image_cluster_map_from_coordinates(
        items,
        coordinates,
        clusters=clusters,
        singletons=singletons,
        method=method,
        warnings=warnings,
    )


def build_image_cluster_map_from_coordinates(
    items: list[dict[str, Any]],
    coordinates: list[tuple[float, float, float]],
    *,
    clusters: list[dict[str, Any]],
    singletons: list[str],
    method: str,
    warnings: list[str] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Serialize an already-computed 3D layout into the stable map payload."""

    asset_ids = [str(item["asset_id"]) for item in items]
    cluster_by_asset: dict[str, str] = {}
    role_by_asset: dict[str, str] = {asset_id: "singleton" for asset_id in singletons}
    similarity_by_asset: dict[str, float | None] = {asset_id: None for asset_id in singletons}
    for cluster in clusters:
        cluster_id = str(cluster.get("cluster_id") or "")
        representative_id = str(cluster.get("representative_asset_id") or "")
        similarities = dict(cluster.get("similarity_to_representative") or {})
        for asset_id in [str(value) for value in cluster.get("members", [])]:
            cluster_by_asset[asset_id] = cluster_id
            role_by_asset[asset_id] = "representative" if asset_id == representative_id else "member"
            similarity_by_asset[asset_id] = similarities.get(asset_id)
    nodes: list[dict[str, Any]] = []
    for index, asset_id in enumerate(asset_ids):
        x, y, z = coordinates[index] if index < len(coordinates) else (0.5, 0.5, 0.5)
        nodes.append(
            {
                "asset_id": asset_id,
                "cluster_id": cluster_by_asset.get(asset_id),
                "role": role_by_asset.get(asset_id, "member"),
                "x": round(float(x), 6),
                "y": round(float(y), 6),
                "z": round(float(z), 6),
                "similarity_to_representative": similarity_by_asset.get(asset_id),
            }
        )
    edges = []
    for cluster in clusters:
        cluster_id = str(cluster.get("cluster_id") or "")
        for edge in cluster.get("preview_edges", []):
            edges.append(
                {
                    "cluster_id": cluster_id,
                    "source_asset_id": str(edge.get("source_asset_id") or ""),
                    "target_asset_id": str(edge.get("target_asset_id") or ""),
                    "similarity": float(edge.get("similarity") or 0.0),
                }
            )
    layout = {
        "method": method,
        "random_seed": 42,
        "coordinate_space": "unit_cube",
        "point_count": len(nodes),
    }
    return layout, nodes, edges, list(warnings or [])
