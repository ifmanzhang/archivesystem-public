from __future__ import annotations

from typing import Any


DEFAULT_SIMILARITY_PRESET = "balanced_visual"
SIMILARITY_FEATURES = (
    ("openclip", "OpenCLIP"),
    ("dinov2", "DINOv2"),
    ("color", "颜色"),
    ("near_duplicate_hash", "近重复哈希"),
    ("composition_edges", "构图/边缘"),
    ("crop_local", "裁切局部匹配"),
    ("texture", "纹理"),
    ("exif_time_device", "EXIF 时间/设备"),
)
SIMILARITY_PRESET_LABELS = {
    "balanced_visual": "视觉综合",
    "near_duplicate": "近重复",
    "semantic": "语义优先",
    "color_mood": "颜色氛围",
    "time_place": "时间地点",
}
SIMILARITY_PRESET_WEIGHTS = {
    "balanced_visual": {
        "openclip": 35,
        "dinov2": 25,
        "color": 10,
        "near_duplicate_hash": 5,
        "composition_edges": 10,
        "crop_local": 10,
        "texture": 3,
        "exif_time_device": 2,
    },
    "near_duplicate": {
        "openclip": 10,
        "dinov2": 15,
        "color": 15,
        "near_duplicate_hash": 25,
        "composition_edges": 10,
        "crop_local": 20,
        "texture": 5,
        "exif_time_device": 0,
    },
    "semantic": {
        "openclip": 60,
        "dinov2": 25,
        "color": 5,
        "near_duplicate_hash": 0,
        "composition_edges": 3,
        "crop_local": 5,
        "texture": 0,
        "exif_time_device": 2,
    },
    "color_mood": {
        "openclip": 15,
        "dinov2": 10,
        "color": 45,
        "near_duplicate_hash": 5,
        "composition_edges": 5,
        "crop_local": 5,
        "texture": 10,
        "exif_time_device": 5,
    },
    "time_place": {
        "openclip": 20,
        "dinov2": 15,
        "color": 10,
        "near_duplicate_hash": 0,
        "composition_edges": 5,
        "crop_local": 5,
        "texture": 0,
        "exif_time_device": 45,
    },
}


def image_cluster_similarity_profile(request: Any) -> dict[str, Any]:
    preset = request.similarity_preset if request.similarity_preset in SIMILARITY_PRESET_WEIGHTS else DEFAULT_SIMILARITY_PRESET
    preset_weights = SIMILARITY_PRESET_WEIGHTS[preset]
    custom_weights = _clean_similarity_weights(request.similarity_weights)
    weights = {
        feature_id: custom_weights.get(feature_id, preset_weights.get(feature_id, 0))
        for feature_id, _label in SIMILARITY_FEATURES
    }
    return {
        "preset": preset,
        "preset_label": SIMILARITY_PRESET_LABELS[preset],
        "weights": weights,
        "weight_source": "custom" if custom_weights else "preset",
        "active_features": [feature_id for feature_id, value in weights.items() if value > 0],
    }


def image_cluster_weighted_similarity_summary(
    profile: dict[str, Any],
    availability: list[dict[str, Any]],
) -> dict[str, Any]:
    weights = dict(profile.get("weights") or {})
    available_ids = {str(item.get("feature_id")) for item in availability if item.get("available")}
    active_weights = {
        feature_id: float(value)
        for feature_id, value in weights.items()
        if feature_id in available_ids and _safe_float(value) > 0
    }
    total = sum(active_weights.values())
    normalized = {feature_id: (value / total if total > 0 else 0.0) for feature_id, value in active_weights.items()}
    return {
        "active_weight_total": total,
        "normalized_weights": normalized,
        "note": "当前聚类按可用特征加权计算；单张图片缺失某项特征时，会按该图片对可用特征自动归一。",
    }


def _clean_similarity_weights(raw: Any) -> dict[str, float]:
    if not isinstance(raw, dict):
        return {}
    allowed = {feature_id for feature_id, _label in SIMILARITY_FEATURES}
    cleaned: dict[str, float] = {}
    for key, value in raw.items():
        feature_id = str(key)
        if feature_id not in allowed:
            continue
        number = _safe_float(value)
        if number < 0:
            continue
        cleaned[feature_id] = number
    return cleaned


def _safe_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0
