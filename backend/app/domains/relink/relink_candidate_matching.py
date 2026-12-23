from __future__ import annotations

import os
from pathlib import Path

from backend.app.dtos.relink import MissingRelinkAsset

RelinkFileKey = tuple[str, str, int]


def iter_relink_search_files(search_root: Path):
    for current, dirnames, filenames in os.walk(search_root):
        if ".archivesystem" in dirnames:
            dirnames.remove(".archivesystem")
        for filename in filenames:
            path = Path(current) / filename
            if ".archivesystem" in path.parts or not path.is_file():
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            yield path, stat


def file_match_key(path: Path, size_bytes: int) -> RelinkFileKey:
    return (path.name.lower(), path.suffix.lower().lstrip(".") or "unknown", size_bytes)


def missing_asset_match_key(asset: MissingRelinkAsset) -> RelinkFileKey:
    return (Path(asset["relative_path"]).name.lower(), asset["file_format"], asset["size_bytes"])


def filename_candidate_index(search_root: Path) -> dict[RelinkFileKey, list[Path]]:
    candidates: dict[RelinkFileKey, list[Path]] = {}
    for path, stat in iter_relink_search_files(search_root):
        candidates.setdefault(file_match_key(path, stat.st_size), []).append(path)
    return candidates


def candidate_confidence(matches: list[Path]) -> str:
    return "high" if len(matches) == 1 else "conflict"


def relink_root_anchor(root_path: str, search_root: Path) -> Path:
    root = Path(root_path)
    return root.resolve() if root.exists() else search_root.resolve()

