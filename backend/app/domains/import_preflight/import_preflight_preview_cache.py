from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import threading

from backend.app.core.ids import new_id
from backend.app.domains.thumbnails.derivatives import is_valid_jpeg_bytes, thumbnail_bytes_with_method


PREFLIGHT_PREVIEW_CACHE_DIRNAME = "import_preflight_previews"
PREFLIGHT_PREVIEW_CACHE_VERSION = "orientation-v2"
RAW_PREVIEW_WORKERS = 8
_RAW_PREVIEW_SEMAPHORE = threading.BoundedSemaphore(RAW_PREVIEW_WORKERS)


def cleanup_preview_cache(settings) -> None:
    _remove_directory_within(_preview_cache_root(settings), settings.derived_dir)


def cleanup_plan_preview_cache(settings, plan_id: str) -> None:
    _remove_directory_within(_preview_plan_cache_dir(settings, plan_id), _preview_cache_root(settings))


def cached_raw_preview_file(settings, plan_id: str, item_id: str, path: Path) -> tuple[Path, str] | None:
    cache_path = _preview_item_cache_file(settings, plan_id, item_id)
    if cache_path.exists() and cache_path.is_file():
        return cache_path, "image/jpeg"
    with _RAW_PREVIEW_SEMAPHORE:
        if cache_path.exists() and cache_path.is_file():
            return cache_path, "image/jpeg"
        thumbnail, _method = thumbnail_bytes_with_method(path, raw_full_decode_fallback=False)
        if not thumbnail or not is_valid_jpeg_bytes(thumbnail):
            return None
        _write_cache_file(cache_path, thumbnail)
    return cache_path, "image/jpeg"


def _preview_cache_root(settings) -> Path:
    return settings.derived_dir / PREFLIGHT_PREVIEW_CACHE_DIRNAME


def _preview_plan_cache_dir(settings, plan_id: str) -> Path:
    return _preview_cache_root(settings) / _cache_key(plan_id)


def _preview_item_cache_file(settings, plan_id: str, item_id: str) -> Path:
    return _preview_plan_cache_dir(settings, plan_id) / f"{_cache_key(item_id)}-{PREFLIGHT_PREVIEW_CACHE_VERSION}.jpg"


def _cache_key(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "surrogateescape")).hexdigest()


def _write_cache_file(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_target = target.with_name(f"{target.name}.{new_id()}.tmp")
    try:
        tmp_target.write_bytes(data)
        os.replace(tmp_target, target)
    finally:
        try:
            if tmp_target.exists():
                tmp_target.unlink()
        except OSError:
            pass


def _remove_directory_within(target: Path, allowed_root: Path) -> None:
    root = allowed_root.resolve()
    resolved = target.resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        return
    if resolved == root or not resolved.exists():
        return
    shutil.rmtree(resolved, ignore_errors=True)
