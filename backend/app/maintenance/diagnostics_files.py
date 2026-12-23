from __future__ import annotations

from pathlib import Path


def _path_tree_stats(path: Path) -> tuple[int, int]:
    details = _path_tree_details(path)
    return int(details["files"]), int(details["bytes"])


def _path_tree_details(path: Path) -> dict[str, int]:
    if not path.exists():
        return {"files": 0, "bytes": 0, "links": 0}
    if path.is_symlink():
        try:
            return {"files": 1, "bytes": int(path.lstat().st_size), "links": 1}
        except OSError:
            return {"files": 1, "bytes": 0, "links": 1}
    if path.is_file():
        try:
            return {"files": 1, "bytes": int(path.stat().st_size), "links": 0}
        except OSError:
            return {"files": 1, "bytes": 0, "links": 0}
    files = 0
    bytes_total = 0
    links = 0
    for item in path.rglob("*"):
        try:
            if item.is_symlink():
                files += 1
                links += 1
                bytes_total += int(item.lstat().st_size)
            elif item.is_file():
                files += 1
                bytes_total += int(item.stat().st_size)
        except OSError:
            continue
    return {"files": files, "bytes": bytes_total, "links": links}


def _count_matching_files(path: Path, suffixes: tuple[str, ...]) -> int:
    if not path.exists() or not path.is_dir():
        return 0
    count = 0
    for item in path.rglob("*"):
        name = item.name.lower()
        if item.is_file() and (name.endswith(suffixes) or "incomplete" in name):
            count += 1
    return count


