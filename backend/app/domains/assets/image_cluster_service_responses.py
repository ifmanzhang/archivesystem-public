from __future__ import annotations

from typing import Any, Callable

from backend.app.domains.assets.image_cluster_service_helpers import (
    _job_response,
    _map_node_response,
    _node_response,
)


ImageClusterAssetLoader = Callable[[list[str]], dict[str, Any]]

IMAGE_CLUSTER_MAP_NODE_RESPONSE_LIMIT = 1800
IMAGE_CLUSTER_MAP_EDGE_RESPONSE_LIMIT = 3600


def image_cluster_result_response(
    job: dict[str, Any],
    progress: dict[str, Any],
    result: dict[str, Any] | None,
    *,
    load_assets: ImageClusterAssetLoader,
) -> dict[str, Any]:
    source = result or progress
    cluster_sources = list((result or {}).get("clusters", []))
    singletons = list((result or {}).get("singletons", []))[:24]
    all_map_nodes = list(source.get("map_nodes") or [])
    representative_ids = {
        str(cluster.get("representative_asset_id") or "")
        for cluster in cluster_sources
        if str(cluster.get("representative_asset_id") or "")
    }
    map_nodes = _bounded_map_nodes(all_map_nodes, representative_ids=representative_ids)
    asset_ids = _unique_asset_ids(
        [
            *(str(asset_id) for cluster in cluster_sources for asset_id in cluster.get("preview_node_asset_ids", [])),
            *singletons,
            *(str(node.get("asset_id") or "") for node in map_nodes),
        ]
    )
    assets = load_assets(asset_ids) if asset_ids else {}
    clusters = [image_cluster_group_response(cluster, assets=assets) for cluster in cluster_sources]
    all_map_edges = list(source.get("map_edges") or [])
    map_edges = (
        all_map_edges
        if len(all_map_nodes) <= IMAGE_CLUSTER_MAP_NODE_RESPONSE_LIMIT
        and len(all_map_edges) <= IMAGE_CLUSTER_MAP_EDGE_RESPONSE_LIMIT
        else _bounded_map_edges(all_map_edges, map_nodes)
    )
    map_layout = _map_layout_with_total_point_count(source.get("map_layout"), total_points=len(all_map_nodes))
    warnings = list(source.get("warnings") or [])
    if len(map_nodes) < len(all_map_nodes):
        warnings.append(
            f"三维地图共有 {len(all_map_nodes)} 个点；主响应按代表图优先、确定性顺序内联前 {len(map_nodes)} 个点。"
        )
    return {
        "job": _job_response(job, progress=progress, result=result),
        "run_id": source.get("run_id"),
        "generated_at": source.get("generated_at"),
        "scope_label": source.get("scope_label"),
        "scope_hash": source.get("scope_hash"),
        "model_id": source.get("model_id"),
        "qdrant_collection": source.get("qdrant_collection"),
        "tightness": str(source.get("tightness") or progress.get("tightness") or "standard"),
        "similarity_profile": source.get("similarity_profile") or progress.get("similarity_profile"),
        "feature_availability": list(source.get("feature_availability") or progress.get("feature_availability") or []),
        "weighted_similarity_summary": source.get("weighted_similarity_summary") or progress.get("weighted_similarity_summary"),
        "missing_vector_policy": source.get("missing_vector_policy") or progress.get("missing_vector_policy"),
        "large_scope_policy": source.get("large_scope_policy") or progress.get("large_scope_policy"),
        "algorithm_mode": source.get("algorithm_mode"),
        "stale": source.get("stale"),
        "total_images": int(source.get("total_images") or 0),
        "vector_images": int(source.get("vector_images") or 0),
        "missing_vectors": int(source.get("missing_vectors") or 0),
        "clustered_images": int(source.get("clustered_images") or 0),
        "singleton_images": int(source.get("singleton_images") or 0),
        "cluster_count": int(source.get("cluster_count") or 0),
        "warnings": warnings,
        "map_layout": map_layout,
        "map_nodes": [_map_node_response(node, assets) for node in map_nodes],
        "map_edges": map_edges,
        "clusters": clusters,
        "singletons": {
            "count": int(source.get("singleton_images") or len((result or {}).get("singletons", [])) or 0),
            "preview_nodes": [
                _node_response(assets[asset_id], role="singleton", similarity=None)
                for asset_id in singletons
                if asset_id in assets
            ],
        },
    }


def _bounded_map_nodes(
    nodes: list[dict[str, Any]],
    *,
    representative_ids: set[str],
    limit: int = IMAGE_CLUSTER_MAP_NODE_RESPONSE_LIMIT,
) -> list[dict[str, Any]]:
    """Keep small maps byte-for-byte ordered and cap large maps predictably."""

    if len(nodes) <= limit:
        return nodes
    prioritized = [
        node
        for node in nodes
        if str(node.get("role") or "") == "representative" or str(node.get("asset_id") or "") in representative_ids
    ]
    ordinary = [
        node
        for node in nodes
        if str(node.get("role") or "") != "representative" and str(node.get("asset_id") or "") not in representative_ids
    ]
    return [*prioritized, *ordinary][: max(0, int(limit))]


def _bounded_map_edges(
    edges: list[dict[str, Any]],
    visible_nodes: list[dict[str, Any]],
    *,
    limit: int = IMAGE_CLUSTER_MAP_EDGE_RESPONSE_LIMIT,
) -> list[dict[str, Any]]:
    visible_ids = {str(node.get("asset_id") or "") for node in visible_nodes if str(node.get("asset_id") or "")}
    if not visible_ids:
        return []
    output: list[dict[str, Any]] = []
    for edge in edges:
        if str(edge.get("source_asset_id") or "") not in visible_ids:
            continue
        if str(edge.get("target_asset_id") or "") not in visible_ids:
            continue
        output.append(edge)
        if len(output) >= limit:
            break
    return output


def _map_layout_with_total_point_count(value: Any, *, total_points: int) -> Any:
    if not isinstance(value, dict):
        return value
    layout = dict(value)
    recorded_total = _non_negative_int(layout.get("point_count"))
    layout["point_count"] = max(recorded_total, max(0, int(total_points)))
    return layout


def _non_negative_int(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def image_cluster_group_response(
    cluster: dict[str, Any],
    *,
    load_assets: ImageClusterAssetLoader | None = None,
    assets: dict[str, Any] | None = None,
) -> dict[str, Any]:
    node_ids = [str(asset_id) for asset_id in cluster.get("preview_node_asset_ids", [])]
    resolved_assets = assets
    if resolved_assets is None:
        if load_assets is None:
            raise ValueError("load_assets is required when assets are not preloaded")
        resolved_assets = load_assets(node_ids)
    representative_id = str(cluster.get("representative_asset_id") or "")
    similarities = dict(cluster.get("similarity_to_representative") or {})
    return {
        "cluster_id": str(cluster.get("cluster_id") or ""),
        "group_id": str(cluster.get("group_id") or cluster.get("cluster_id") or "") or None,
        "canonical_group_id": cluster.get("canonical_group_id"),
        "label": str(cluster.get("label") or ""),
        "status": cluster.get("status"),
        "reviewed": cluster.get("reviewed"),
        "collection_id": cluster.get("collection_id"),
        "size": int(cluster.get("size") or 0),
        "average_similarity": cluster.get("average_similarity"),
        "max_similarity": cluster.get("max_similarity"),
        "representative_asset_id": representative_id or None,
        "preview_nodes": [
            _node_response(
                resolved_assets[asset_id],
                role="representative" if asset_id == representative_id else "member",
                similarity=similarities.get(asset_id),
            )
            for asset_id in node_ids
            if asset_id in resolved_assets
        ],
        "preview_edges": list(cluster.get("preview_edges", [])),
        "edge_count": int(cluster.get("edge_count") or 0),
    }


def image_cluster_groups_response(
    clusters: list[dict[str, Any]],
    *,
    load_assets: ImageClusterAssetLoader,
) -> list[dict[str, Any]]:
    asset_ids = _unique_asset_ids(
        [str(asset_id) for cluster in clusters for asset_id in cluster.get("preview_node_asset_ids", [])]
    )
    assets = load_assets(asset_ids) if asset_ids else {}
    return [image_cluster_group_response(cluster, assets=assets) for cluster in clusters]


def _unique_asset_ids(asset_ids: list[str]) -> list[str]:
    return list(dict.fromkeys(asset_id for asset_id in asset_ids if asset_id))
