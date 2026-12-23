from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.app.core.config import Settings
from backend.app.domains.storage.storage_cleanup_planning import normalized_cleanup_types


DEFAULT_DERIVED_CLEANUP_TYPES = [
    "thumbnails",
    "full_previews",
    "adjusted_previews",
    "video_proxies",
    "video_keyframes",
]


DERIVED_CLEANUP_DIRS = {
    "thumbnails": "thumbnails",
    "full_previews": "previews",
    "adjusted_previews": "adjusted_previews",
    "video_proxies": "video_proxies",
    "video_keyframes": "video_keyframes",
}
DERIVED_CLEANUP_LABELS = {
    "thumbnails": "未引用缩略图文件",
    "full_previews": "未引用预览文件",
    "adjusted_previews": "未引用调整预览文件",
    "video_proxies": "未引用视频代理文件",
    "video_keyframes": "未引用视频关键帧文件",
    "temp_video_proxies": "临时视频代理残留",
}


def normalized_diagnostic_cleanup_types(types: list[str] | None) -> list[str]:
    return normalized_cleanup_types(types or DEFAULT_DERIVED_CLEANUP_TYPES)


def _unused_derived_files(settings: Settings, conn, cleanup_types: list[str]) -> list[dict[str, Any]]:
    referenced = _referenced_derived_paths(conn)
    derived_root = settings.derived_dir.resolve()
    files: list[dict[str, Any]] = []
    for cleanup_type in cleanup_types:
        relative_dir = DERIVED_CLEANUP_DIRS.get(cleanup_type)
        if not relative_dir:
            continue
        root = derived_root / relative_dir
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            try:
                relative_path = path.resolve().relative_to(derived_root).as_posix()
            except ValueError:
                continue
            if relative_path in referenced:
                continue
            try:
                size = path.stat().st_size
            except OSError:
                size = 0
            files.append(
                {
                    "type": cleanup_type,
                    "root": "derived",
                    "relative_path": relative_path,
                    "path": path.resolve(),
                    "bytes": int(size),
                }
            )
    return files


def _unused_temp_video_proxy_files(settings: Settings) -> list[dict[str, Any]]:
    temp_root = settings.temp_dir.resolve()
    files: list[dict[str, Any]] = []
    for proxy_root in (temp_root / "video_proxies", temp_root / "video_proxy_work"):
        if not proxy_root.exists():
            continue
        for path in sorted(proxy_root.rglob("*")):
            if not path.is_file():
                continue
            try:
                relative_path = path.resolve().relative_to(temp_root).as_posix()
            except ValueError:
                continue
            try:
                size = path.stat().st_size
            except OSError:
                size = 0
            files.append(
                {
                    "type": "temp_video_proxies",
                    "root": "temp",
                    "relative_path": relative_path,
                    "path": path.resolve(),
                    "bytes": int(size),
                }
            )
    return files


def _referenced_derived_paths(conn) -> set[str]:
    rows = conn.execute(
        """
        SELECT COALESCE(artifact_path, relative_path) AS artifact_path
        FROM derived_artifacts
        WHERE artifact_path IS NOT NULL OR relative_path IS NOT NULL
        """
    ).fetchall()
    return {str(row["artifact_path"] or "").replace("\\", "/").lstrip("/") for row in rows if row["artifact_path"]}


def _unused_file_type_totals(files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    totals: dict[str, dict[str, Any]] = {}
    for item in files:
        cleanup_type = str(item["type"])
        current = totals.setdefault(
            cleanup_type,
            {
                "type": cleanup_type,
                "label": DERIVED_CLEANUP_LABELS.get(cleanup_type, cleanup_type),
                "items": 0,
                "bytes": 0,
            },
        )
        current["items"] += 1
        current["bytes"] += int(item.get("bytes", 0) or 0)
    return [totals[key] for key in sorted(totals)]


def _unused_file_groups(files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    for item in files:
        cleanup_type = str(item["type"])
        relative_path = str(item["relative_path"])
        folder_path = str(Path(relative_path).parent).replace("\\", "/")
        key = (cleanup_type, folder_path)
        group = groups.setdefault(
            key,
            {
                "type": cleanup_type,
                "type_label": DERIVED_CLEANUP_LABELS.get(cleanup_type, cleanup_type),
                "folder_path": folder_path,
                "items": 0,
                "bytes": 0,
                "sample_asset_paths": [],
                "sample_artifact_paths": [],
            },
        )
        group["items"] += 1
        group["bytes"] += int(item.get("bytes", 0) or 0)
        if len(group["sample_artifact_paths"]) < 5:
            group["sample_artifact_paths"].append(str(item["path"]))
    return sorted(groups.values(), key=lambda group: (str(group["type"]), str(group["folder_path"])))


def _delete_unused_derived_files(settings: Settings, conn, payload: dict[str, Any]) -> list[str]:
    files = payload.get("files", []) if isinstance(payload, dict) else []
    referenced = _referenced_derived_paths(conn)
    deleted: list[str] = []
    for item in files:
        relative_path = str(item.get("relative_path") or "").replace("\\", "/").lstrip("/")
        root = str(item.get("root") or "derived")
        path = Path(str(item.get("path") or "")).resolve()
        _assert_unused_cache_file_allowed(settings, path, relative_path, root, referenced)
        if not path.exists():
            continue
        path.unlink()
        deleted.append(str(path))
        if root == "temp":
            _prune_empty_cache_parents(path.parent, stop_at=settings.temp_dir / relative_path.split("/", 1)[0])
        else:
            _prune_empty_cache_parents(path.parent, stop_at=settings.derived_dir / relative_path.split("/", 1)[0])
    return deleted


def _assert_unused_cache_file_allowed(settings: Settings, path: Path, relative_path: str, root: str, referenced: set[str]) -> None:
    if not relative_path:
        raise ValueError("cache cleanup path is empty")
    if root == "temp":
        temp_root = settings.temp_dir.resolve()
        expected = (temp_root / relative_path).resolve()
        if relative_path.split("/", 1)[0] not in {"video_proxies", "video_proxy_work"}:
            raise ValueError("temp cache cleanup is limited to video proxy runtime folders")
        if path != expected:
            raise ValueError("temp cache cleanup path does not match relative path")
        if temp_root != path and temp_root not in path.parents:
            raise ValueError("temp cache cleanup path escapes archive_data/temp")
        return
    if relative_path in referenced:
        raise ValueError("derived file is still referenced by SQLite")
    top_dir = relative_path.split("/", 1)[0]
    if top_dir not in set(DERIVED_CLEANUP_DIRS.values()):
        raise ValueError("derived file type is not allowed for diagnostics cleanup")
    derived_root = settings.derived_dir.resolve()
    expected = (derived_root / relative_path).resolve()
    if path != expected:
        raise ValueError("derived cleanup path does not match relative path")
    if derived_root != path and derived_root not in path.parents:
        raise ValueError("derived cleanup path escapes archive_data/derived")


def _prune_empty_cache_parents(path: Path, *, stop_at: Path) -> None:
    stop = stop_at.resolve()
    current = path
    while True:
        try:
            resolved = current.resolve()
            if resolved == stop or stop not in resolved.parents:
                return
            current.rmdir()
        except OSError:
            return
        current = current.parent
