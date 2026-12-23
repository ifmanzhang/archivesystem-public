from __future__ import annotations

import os
from pathlib import Path

TMP_SUFFIX = ".archivesystem.tmp"



def is_link_path(path: Path) -> bool:
    if path.suffix.lower() == ".lnk":
        return True
    try:
        if path.is_symlink():
            return True
        stat_result = path.stat(follow_symlinks=False)
    except OSError:
        return False
    attrs = getattr(stat_result, "st_file_attributes", 0)
    return bool(attrs & getattr(os.stat_result, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def is_relative_path_safe(relative_path: str) -> bool:
    path = Path(relative_path)
    return not path.is_absolute() and ".." not in path.parts and ".archivesystem" not in path.parts


def root_label(path: Path) -> str:
    return path.name or path.anchor.rstrip("\\/") or str(path)


def validate_roots(source_root: Path, destination_root: Path) -> None:
    source = source_root.resolve()
    destination = destination_root.resolve()
    if source == destination:
        raise ValueError("source and destination directories must be different")
    if source in destination.parents:
        raise ValueError("destination directory cannot be inside the source directory")
    if ".archivesystem" in source.parts or ".archivesystem" in destination.parts:
        raise ValueError("copy/verify cannot use .archivesystem as source or destination")


def remove_tmp_for_relative(destination_root: Path, relative_path: str) -> None:
    if not is_relative_path_safe(relative_path):
        return
    tmp_path = (destination_root / Path(relative_path)).with_name(Path(relative_path).name + TMP_SUFFIX)
    try:
        tmp_path.unlink(missing_ok=True)
    except OSError:
        pass



