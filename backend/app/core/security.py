from __future__ import annotations

import hashlib
from pathlib import Path


SIDECAR_DIRNAME = ".archivesystem"


def resolve_directory(path: str | Path) -> Path:
    resolved = Path(path).expanduser().resolve()
    if not resolved.exists() or not resolved.is_dir():
        raise ValueError(f"素材根目录必须是已存在的目录：{resolved}")
    return resolved


def legacy_sidecar_path(root: Path) -> Path:
    return root / SIDECAR_DIRNAME


def ensure_app_derived(app_data: Path) -> Path:
    derived = app_data / "derived"
    (derived / "thumbnails").mkdir(parents=True, exist_ok=True)
    (derived / "previews").mkdir(parents=True, exist_ok=True)
    (derived / "video_proxies").mkdir(parents=True, exist_ok=True)
    (derived / "video_keyframes").mkdir(parents=True, exist_ok=True)
    (app_data / "video_luts").mkdir(parents=True, exist_ok=True)
    (app_data / "reports" / "copy_verify").mkdir(parents=True, exist_ok=True)
    (app_data / "logs").mkdir(parents=True, exist_ok=True)
    (app_data / "temp").mkdir(parents=True, exist_ok=True)
    return derived


def relative_to_root(root: Path, candidate: Path) -> str:
    resolved_root = root.resolve()
    resolved_candidate = candidate.resolve()
    try:
        relative = resolved_candidate.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError("路径超出了素材根目录边界") from exc
    return relative.as_posix()


def is_sidecar_path(root: Path, candidate: Path) -> bool:
    try:
        parts = candidate.resolve().relative_to(root.resolve()).parts
    except ValueError:
        return False
    return bool(parts) and parts[0] == SIDECAR_DIRNAME


def path_hash(path: Path) -> str:
    return hashlib.sha256(str(path.resolve()).encode("utf-8")).hexdigest()


def safe_artifact_relative_path(asset_id: str, suffix: str) -> str:
    return f"thumbnails/asset_{asset_id}.{suffix}"


def safe_preview_relative_path(asset_id: str, suffix: str = "jpg") -> str:
    return f"previews/asset_{asset_id}.{suffix}"


def safe_video_proxy_relative_path(asset_id: str, suffix: str = "mp4") -> str:
    return f"video_proxies/asset_{asset_id}.{suffix}"


def safe_video_keyframe_relative_path(asset_id: str, shot_index: int, keyframe_index: int = 0, suffix: str = "jpg") -> str:
    return f"video_keyframes/asset_{asset_id}/shot_{shot_index:05d}_kf_{keyframe_index}.{suffix}"
