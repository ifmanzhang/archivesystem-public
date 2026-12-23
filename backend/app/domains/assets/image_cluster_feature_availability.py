from __future__ import annotations

from typing import Any

from backend.app.domains.assets.image_cluster_similarity import SIMILARITY_FEATURES


def image_cluster_feature_availability(
    _request: Any,
    *,
    vector_feature_counts: dict[str, int] | None = None,
    total_images: int | None = None,
    dinov2_enabled: bool = False,
) -> list[dict[str, Any]]:
    feature_counts = vector_feature_counts or {}
    total = max(0, int(total_images or 0))
    openclip_count = int(feature_counts.get("openclip", total or 0))
    dinov2_count = int(feature_counts.get("dinov2", 0))
    unavailable_reason = "将在后续 v2 里程碑中接入；当前尚未参与加权聚类。"
    return [
        {
            "feature_id": feature_id,
            "label": label,
            "available": _feature_available(
                feature_id,
                openclip_count=openclip_count,
                dinov2_count=dinov2_count,
                feature_counts=feature_counts,
                total_images=total,
                dinov2_enabled=dinov2_enabled,
            ),
            "reason": _feature_availability_reason(
                feature_id,
                openclip_count=openclip_count,
                dinov2_count=dinov2_count,
                feature_counts=feature_counts,
                total_images=total,
                dinov2_enabled=dinov2_enabled,
                fallback_reason=unavailable_reason,
            ),
            "available_images": _feature_available_count(
                feature_id,
                openclip_count=openclip_count,
                dinov2_count=dinov2_count,
                feature_counts=feature_counts,
            ),
            "missing_images": _feature_missing_count(
                feature_id,
                openclip_count=openclip_count,
                dinov2_count=dinov2_count,
                feature_counts=feature_counts,
                total_images=total,
                dinov2_enabled=dinov2_enabled,
            ),
        }
        for feature_id, label in SIMILARITY_FEATURES
    ]


def _feature_available(
    feature_id: str,
    *,
    openclip_count: int,
    dinov2_count: int,
    feature_counts: dict[str, int],
    total_images: int,
    dinov2_enabled: bool,
) -> bool:
    if feature_id == "openclip":
        return total_images == 0 or openclip_count > 0
    if feature_id == "dinov2":
        return dinov2_enabled and dinov2_count > 0
    if feature_id in feature_counts:
        return int(feature_counts.get(feature_id, 0)) > 0
    return False


def _feature_available_count(
    feature_id: str,
    *,
    openclip_count: int,
    dinov2_count: int,
    feature_counts: dict[str, int],
) -> int:
    if feature_id == "openclip":
        return openclip_count
    if feature_id == "dinov2":
        return dinov2_count
    return int(feature_counts.get(feature_id, 0))


def _feature_missing_count(
    feature_id: str,
    *,
    openclip_count: int,
    dinov2_count: int,
    feature_counts: dict[str, int],
    total_images: int,
    dinov2_enabled: bool,
) -> int:
    if feature_id == "openclip":
        return max(0, total_images - openclip_count)
    if feature_id == "dinov2" and dinov2_enabled:
        return max(0, total_images - dinov2_count)
    if feature_id in feature_counts:
        return max(0, total_images - int(feature_counts.get(feature_id, 0)))
    return 0


def _feature_availability_reason(
    feature_id: str,
    *,
    openclip_count: int,
    dinov2_count: int,
    feature_counts: dict[str, int],
    total_images: int,
    dinov2_enabled: bool,
    fallback_reason: str,
) -> str:
    if feature_id == "openclip":
        if total_images and openclip_count < total_images:
            return f"OpenCLIP 向量可用 {openclip_count}/{total_images}；缺失图片会跳过。"
        return "当前主聚类向量来源。"
    if feature_id == "dinov2":
        if not dinov2_enabled:
            return "DINOv2 向量未启用。"
        if total_images and dinov2_count < total_images:
            return f"DINOv2 向量可用 {dinov2_count}/{total_images}；后续可选择生成缺失向量或跳过重算权重。"
        return "DINOv2 向量已可用于后续加权聚类。"
    if feature_id in feature_counts:
        available = int(feature_counts.get(feature_id, 0))
        if total_images and available < total_images:
            return f"临时特征可用 {available}/{total_images}；缺失图片会在后续加权时自动重新分配权重。"
        return "临时特征已在本次聚类任务内计算；不会写入长期数据库。"
    return fallback_reason
