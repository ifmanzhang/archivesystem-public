from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

from backend.app.core.security import SIDECAR_DIRNAME, path_hash, relative_to_root
from backend.app.domains.copy_verify.copy_verify_file import hash_file
from backend.app.media_types import (
    JPEG_EXTENSIONS,
    content_signature_for,
    is_ignored_filesystem_entry,
    media_type_for,
)


def scan_preflight_items(
    *,
    selected_path: Path,
    target: dict[str, Any],
    media_types: list[str],
    include_jpegs: bool,
    dedupe_strategy: str,
    existing_assets: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], str]:
    target_root_id = target.get("root_id")
    target_root_path = Path(target.get("root_path") or selected_path)
    by_target_relative = {
        item["relative_path"]: item
        for item in existing_assets
        if target_root_id and item["root_id"] == target_root_id
    }
    by_abs_hash: dict[str, list[dict[str, Any]]] = {}
    by_signature: dict[str, list[dict[str, Any]]] = {}
    by_name_size: dict[tuple[str, int], list[dict[str, Any]]] = {}
    by_size: dict[int, list[dict[str, Any]]] = {}
    for item in existing_assets:
        by_abs_hash.setdefault(str(item["absolute_path_hash"]), []).append(item)
        by_signature.setdefault(str(item["content_signature"]), []).append(item)
        by_name_size.setdefault((Path(item["relative_path"]).name.lower(), int(item["size_bytes"] or 0)), []).append(item)
        by_size.setdefault(int(item["size_bytes"] or 0), []).append(item)

    items: list[dict[str, Any]] = []
    signature_hasher = hashlib.sha256()
    source_hash_cache: dict[Path, str] = {}
    existing_hash_cache: dict[str, str | None] = {}
    for file_path in walk_files(selected_path):
        source_relative = relative_to_root(selected_path, file_path)
        target_relative = relative_to_root(target_root_path, file_path) if target_root_id else source_relative
        try:
            stat = file_path.stat()
        except OSError as exc:
            signature_hasher.update(f"{source_relative}\0unreadable\n".encode("utf-8", "surrogateescape"))
            items.append(
                {
                    "source_relative_path": source_relative,
                    "target_relative_path": target_relative,
                    "absolute_path": str(file_path),
                    "file_name": file_path.name,
                    "size_bytes": 0,
                    "mtime_ns": 0,
                    "media_type": None,
                    "file_format": file_path.suffix.lower().lstrip(".") or "unknown",
                    "content_signature": None,
                    "category": "skipped",
                    "reason": f"文件不可读：{exc}",
                }
            )
            continue
        signature_hasher.update(f"{source_relative}\0{stat.st_size}\0{stat.st_mtime_ns}\n".encode("utf-8", "surrogateescape"))
        media_type = media_type_for(file_path)
        file_format = file_path.suffix.lower().lstrip(".") or "unknown"
        base = {
            "source_relative_path": source_relative,
            "target_relative_path": target_relative,
            "absolute_path": str(file_path),
            "file_name": file_path.name,
            "size_bytes": int(stat.st_size),
            "mtime_ns": int(stat.st_mtime_ns),
            "media_type": media_type,
            "file_format": file_format,
            "content_signature": content_signature_for(file_path),
        }
        if media_type is None:
            items.append({**base, "category": "skipped", "reason": "不支持的文件类型"})
            continue
        if media_type not in media_types:
            items.append({**base, "category": "skipped", "reason": "不属于当前导入模式"})
            continue
        if not include_jpegs and media_type == "image" and file_path.suffix.lower() in JPEG_EXTENSIONS:
            items.append({**base, "category": "skipped", "reason": "JPG/JPEG 未勾选导入"})
            continue

        target_match = by_target_relative.get(target_relative)
        if target_match:
            if target_match["content_signature"] == base["content_signature"]:
                items.append(_matched_item(base, "existing", "同一路径已在库", target_match))
            else:
                items.append(_matched_item(base, "changed", "同一路径文件已变化", target_match))
            continue

        absolute_matches = by_abs_hash.get(path_hash(file_path), [])
        exact_existing = next((match for match in absolute_matches if match["content_signature"] == base["content_signature"]), None)
        if exact_existing:
            items.append(_matched_item(base, "existing", "同一文件路径已在库", exact_existing))
            continue

        same_name_candidates = by_name_size.get((str(base["file_name"]).lower(), int(base["size_bytes"] or 0)), [])
        same_name_match = _duplicate_by_same_name_hash(
            file_path,
            base,
            same_name_candidates,
            existing_hash_cache,
            source_hash_cache,
        )
        if same_name_match:
            items.append(_matched_item(base, "duplicate", "同名同大小文件哈希一致", same_name_match))
            continue

        if not same_name_candidates:
            duplicate_match = _duplicate_by_signature(base, by_signature)
            if duplicate_match:
                items.append(_matched_item(base, "duplicate", "快速签名与库内素材一致", duplicate_match))
                continue

        if dedupe_strategy == "xxhash64":
            hash_match = _duplicate_by_full_hash(file_path, base, by_size, existing_hash_cache, source_hash_cache)
            if hash_match:
                items.append(_matched_item(base, "duplicate", "xxHash64 与库内素材一致", hash_match))
                continue

        items.append({**base, "category": "new", "reason": "未在库中发现匹配素材"})
    return items, signature_hasher.hexdigest()


def directory_signature(root: Path) -> str:
    signature_hasher = hashlib.sha256()
    for file_path in walk_files(root):
        relative = relative_to_root(root, file_path)
        try:
            stat = file_path.stat()
        except OSError:
            signature_hasher.update(f"{relative}\0unreadable\n".encode("utf-8", "surrogateescape"))
            continue
        signature_hasher.update(f"{relative}\0{stat.st_size}\0{stat.st_mtime_ns}\n".encode("utf-8", "surrogateescape"))
    return signature_hasher.hexdigest()


def walk_files(root: Path):
    for current_dir, dirnames, filenames in os.walk(root):
        if SIDECAR_DIRNAME in dirnames:
            dirnames.remove(SIDECAR_DIRNAME)
        dirnames[:] = [name for name in dirnames if not is_ignored_filesystem_entry(Path(name))]
        for filename in filenames:
            if is_ignored_filesystem_entry(Path(filename)):
                continue
            yield Path(current_dir) / filename


def _duplicate_by_signature(base: dict[str, Any], by_signature: dict[str, list[dict[str, Any]]]) -> dict[str, Any] | None:
    for match in by_signature.get(str(base["content_signature"]), []):
        if int(match["size_bytes"] or 0) == int(base["size_bytes"] or 0):
            return match
    return None


def _duplicate_by_same_name_hash(
    file_path: Path,
    base: dict[str, Any],
    candidates: list[dict[str, Any]],
    existing_hash_cache: dict[str, str | None],
    source_hash_cache: dict[Path, str],
) -> dict[str, Any] | None:
    if not candidates:
        return None
    source_hash = _source_hash(file_path, source_hash_cache)
    for candidate in candidates:
        existing_hash = _existing_hash(candidate, existing_hash_cache)
        if existing_hash and existing_hash == source_hash:
            return candidate
    return None


def _duplicate_by_full_hash(
    file_path: Path,
    base: dict[str, Any],
    by_size: dict[int, list[dict[str, Any]]],
    existing_hash_cache: dict[str, str | None],
    source_hash_cache: dict[Path, str],
) -> dict[str, Any] | None:
    candidates = by_size.get(int(base["size_bytes"] or 0), [])
    if not candidates:
        return None
    source_hash = _source_hash(file_path, source_hash_cache)
    for candidate in candidates:
        existing_hash = _existing_hash(candidate, existing_hash_cache)
        if existing_hash and existing_hash == source_hash:
            return candidate
    return None


def _source_hash(path: Path, cache: dict[Path, str]) -> str:
    resolved = path.resolve()
    if resolved not in cache:
        cache[resolved] = hash_file(resolved, "xxhash64")
    return cache[resolved]


def _existing_hash(row: dict[str, Any], cache: dict[str, str | None]) -> str | None:
    cache_key = str(row["asset_id"])
    if cache_key in cache:
        return cache[cache_key]
    source_path = Path(row["root_path"]) / str(row["relative_path"])
    if not source_path.exists() or not source_path.is_file():
        cache[cache_key] = None
    else:
        cache[cache_key] = hash_file(source_path, "xxhash64")
    return cache[cache_key]


def _matched_item(base: dict[str, Any], category: str, reason: str, match: dict[str, Any]) -> dict[str, Any]:
    return {
        **base,
        "category": category,
        "reason": reason,
        "match_asset_id": match.get("asset_id"),
        "match_root_id": match.get("root_id"),
        "match_root_name": match.get("root_name"),
        "match_relative_path": match.get("relative_path"),
    }
