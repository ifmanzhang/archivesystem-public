from __future__ import annotations

import os
from pathlib import Path


EXPORTABLE_ARTIFACT_TYPES = {
    "thumbnail",
    "full_preview",
    "adjusted_full_preview",
    "video_proxy",
    "video_keyframe",
}
DERIVED_TOP_LEVEL_DIRS = {
    "thumbnails",
    "previews",
    "adjusted_previews",
    "video_proxies",
    "video_keyframes",
}


def derived_file_path(derived_root_text: str, relative: str) -> str:
    return os.path.join(derived_root_text, *relative.replace("\\", "/").split("/"))


def derived_file_exists(derived_root_text: str, relative: str) -> bool:
    return os.path.isfile(derived_file_path(derived_root_text, relative))


def derived_file_size(derived_root_text: str, relative: str) -> int:
    try:
        return os.path.getsize(derived_file_path(derived_root_text, relative))
    except OSError:
        return 0


def orphan_derived_files(derived_root: Path, referenced: set[str]) -> tuple[int, int, list[str]]:
    if not derived_root.exists():
        return 0, 0, []
    derived_root_text = str(derived_root)
    files = 0
    bytes_total = 0
    samples: list[str] = []
    for top_dir in sorted(DERIVED_TOP_LEVEL_DIRS):
        top_path = os.path.join(derived_root_text, top_dir)
        if not os.path.isdir(top_path):
            continue
        for root, _dirs, names in os.walk(top_path):
            for name in names:
                path = os.path.join(root, name)
                relative = os.path.relpath(path, derived_root_text).replace(os.sep, "/")
                if relative in referenced:
                    continue
                files += 1
                try:
                    bytes_total += os.path.getsize(path)
                except OSError:
                    pass
                if len(samples) < 10:
                    samples.append(relative)
    return files, bytes_total, samples
