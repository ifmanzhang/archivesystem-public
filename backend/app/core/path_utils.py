from __future__ import annotations

from typing import Any

from backend.app.domains.video.video_models import VIDEO_KEYFRAME_TYPE, VIDEO_PROXY_TYPE


def canonical_artifact_type(artifact_type: str) -> str:
    if artifact_type in {"thumbnail", "thumbnail_jpeg"}:
        return "thumbnail"
    if artifact_type in {"full_preview", "full_preview_jpeg", "preview", "previews", "full_previews"}:
        return "full_preview"
    if artifact_type in {"adjusted_full_preview", "adjusted_preview", "adjusted_previews"}:
        return "adjusted_full_preview"
    if artifact_type == VIDEO_PROXY_TYPE:
        return VIDEO_PROXY_TYPE
    if artifact_type == VIDEO_KEYFRAME_TYPE or artifact_type.startswith(f"{VIDEO_KEYFRAME_TYPE}:"):
        return VIDEO_KEYFRAME_TYPE
    return artifact_type


def artifact_relative_path_for(asset_id: str, artifact_type: str) -> str:
    if artifact_type == "thumbnail":
        return f"thumbnails/asset_{asset_id}.jpg"
    if artifact_type == "full_preview":
        return f"previews/asset_{asset_id}.jpg"
    if artifact_type == "adjusted_full_preview":
        return f"adjusted_previews/asset_{asset_id}.jpg"
    if artifact_type == VIDEO_PROXY_TYPE:
        return f"video_proxies/asset_{asset_id}.mp4"
    raise ValueError(f"Unsupported artifact type: {artifact_type}")


def normalize_folder_path(folder_path: str | None) -> str:
    return folder_path.replace("\\", "/").strip("/") if folder_path else ""


def folder_match_clause(folder_path: str | None) -> tuple[str, list[Any]]:
    normalized = normalize_folder_path(folder_path)
    if not normalized:
        return "", []
    clause, params = folder_range_condition("a.relative_path", normalized)
    return f"AND {clause}", params


def folder_range_condition(column: str, folder_path: str) -> tuple[str, list[Any]]:
    normalized = normalize_folder_path(folder_path)
    prefix = f"{normalized}/"
    return f"({column}>=? AND {column}<?)", [prefix, f"{prefix}\uffff"]


def relative_path_in_folder(relative_path: str | None, folder_path: str) -> bool:
    normalized_folder = normalize_folder_path(folder_path)
    if not normalized_folder:
        return True
    normalized_relative = normalize_folder_path(relative_path)
    return normalized_relative == normalized_folder or normalized_relative.startswith(f"{normalized_folder}/")


def normalize_cleanup_type(value: str) -> str:
    normalized = value.strip().lower()
    aliases = {
        "thumbnail": "thumbnails",
        "thumbnail_jpeg": "thumbnails",
        "thumbnails": "thumbnails",
        "full_preview": "full_previews",
        "full_preview_jpeg": "full_previews",
        "preview": "full_previews",
        "previews": "full_previews",
        "full_previews": "full_previews",
        "adjusted_full_preview": "adjusted_previews",
        "adjusted_preview": "adjusted_previews",
        "adjusted_previews": "adjusted_previews",
        "video_proxy": "video_proxies",
        "video_proxies": "video_proxies",
        "video_keyframe": "video_keyframes",
        "video_keyframes": "video_keyframes",
        "embedding": "embeddings",
        "embeddings": "embeddings",
        "vectors": "embeddings",
        "scan_job": "scan_jobs",
        "scan_jobs": "scan_jobs",
        "jobs": "scan_jobs",
    }
    if normalized not in aliases:
        raise ValueError(f"Unsupported cleanup type: {value}")
    return aliases[normalized]


def normalize_media_types(media_types: list[str] | None) -> list[str]:
    allowed = {"image", "video"}
    return sorted({str(item).strip().lower() for item in media_types or [] if str(item).strip().lower() in allowed})


def row_count(row) -> int:
    if row is None:
        return 0
    try:
        return int(row["count"] or 0)
    except Exception:
        try:
            return int(row[0] or 0)
        except Exception:
            return 0


def search_payload_filter(media_types: list[str] | None) -> dict[str, Any] | None:
    if not media_types:
        return None
    payload_filter: dict[str, Any] = {"media_type": media_types}
    if media_types == ["video"]:
        payload_filter["segment_type"] = "video_keyframe"
    return payload_filter
