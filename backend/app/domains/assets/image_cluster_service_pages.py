from __future__ import annotations

from typing import Any, Callable

from backend.app.domains.assets.image_cluster_service_helpers import (
    _cluster_by_id,
    _node_response,
)


ImageClusterAssetLoader = Callable[[list[str]], dict[str, Any]]


def _bounded_page(page: int, page_size: int) -> tuple[int, int]:
    safe_page = max(1, int(page or 1))
    safe_page_size = min(max(1, int(page_size or 80)), 200)
    return safe_page, safe_page_size


def image_cluster_group_page(
    *,
    job_id: str,
    result: dict[str, Any],
    cluster_id: str,
    page: int = 1,
    page_size: int = 80,
    load_assets: ImageClusterAssetLoader,
) -> dict[str, Any]:
    safe_page, safe_page_size = _bounded_page(page, page_size)
    cluster = _cluster_by_id(result, cluster_id)
    members = [str(asset_id) for asset_id in cluster.get("members", [])]
    start = (safe_page - 1) * safe_page_size
    selected = members[start : start + safe_page_size]
    assets = load_assets(selected)
    representative_id = str(cluster.get("representative_asset_id") or "")
    similarities = dict(cluster.get("similarity_to_representative") or {})
    selected_set = set(selected)
    return {
        "job_id": job_id,
        "cluster_id": cluster_id,
        "page": safe_page,
        "page_size": safe_page_size,
        "total": len(members),
        "nodes": [
            _node_response(
                assets[asset_id],
                role="representative" if asset_id == representative_id else "member",
                similarity=similarities.get(asset_id),
            )
            for asset_id in selected
            if asset_id in assets
        ],
        "edges": [
            edge
            for edge in cluster.get("preview_edges", [])
            if edge.get("source_asset_id") in selected_set and edge.get("target_asset_id") in selected_set
        ],
    }


def image_cluster_singletons_page(
    *,
    job_id: str,
    result: dict[str, Any],
    page: int = 1,
    page_size: int = 80,
    load_assets: ImageClusterAssetLoader,
) -> dict[str, Any]:
    safe_page, safe_page_size = _bounded_page(page, page_size)
    singletons = [str(asset_id) for asset_id in result.get("singletons", [])]
    start = (safe_page - 1) * safe_page_size
    selected = singletons[start : start + safe_page_size]
    assets = load_assets(selected)
    return {
        "job_id": job_id,
        "cluster_id": "singletons",
        "page": safe_page,
        "page_size": safe_page_size,
        "total": len(singletons),
        "nodes": [
            _node_response(assets[asset_id], role="singleton", similarity=None)
            for asset_id in selected
            if asset_id in assets
        ],
        "edges": [],
    }
