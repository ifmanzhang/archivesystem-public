from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from backend.app.core.ids import normalize_relative_path
from backend.app.domains.copy_verify.copy_verify_paths import is_link_path
from backend.app.domains.copy_verify.copy_verify_types import CopySourceItem



def enumerate_source_items(source_root: Path) -> tuple[list[CopySourceItem], list[CopySourceItem]]:
    source_root = source_root.resolve()
    files: list[dict[str, Any]] = []
    skipped_links: list[dict[str, Any]] = []

    for current, dirnames, filenames in os.walk(source_root, topdown=True, followlinks=False):
        current_path = Path(current)
        safe_dirs = []
        for dirname in dirnames:
            candidate = current_path / dirname
            relative = normalize_relative_path(str(candidate.relative_to(source_root)))
            if dirname == ".archivesystem" or is_link_path(candidate):
                skipped_links.append(
                    {
                        "relative_path": relative,
                        "file_name": candidate.name,
                        "size_bytes": 0,
                        "mtime_ns": 0,
                        "status": "skipped_link",
                        "error_message": "Link or sidecar directory skipped",
                    }
                )
            else:
                safe_dirs.append(dirname)
        dirnames[:] = safe_dirs

        for filename in filenames:
            candidate = current_path / filename
            relative = normalize_relative_path(str(candidate.relative_to(source_root)))
            if filename == ".archivesystem" or is_link_path(candidate):
                skipped_links.append(
                    {
                        "relative_path": relative,
                        "file_name": candidate.name,
                        "size_bytes": 0,
                        "mtime_ns": 0,
                        "status": "skipped_link",
                        "error_message": "Link skipped",
                    }
                )
                continue
            try:
                stat_result = candidate.stat(follow_symlinks=False)
            except OSError as exc:
                skipped_links.append(
                    {
                        "relative_path": relative,
                        "file_name": candidate.name,
                        "size_bytes": 0,
                        "mtime_ns": 0,
                        "status": "read_error",
                        "error_message": str(exc),
                    }
                )
                continue
            if not candidate.is_file():
                skipped_links.append(
                    {
                        "relative_path": relative,
                        "file_name": candidate.name,
                        "size_bytes": 0,
                        "mtime_ns": 0,
                        "status": "skipped_unsupported",
                        "error_message": "Unsupported filesystem entry",
                    }
                )
                continue
            files.append(
                {
                    "relative_path": relative,
                    "file_name": candidate.name,
                    "size_bytes": stat_result.st_size,
                    "mtime_ns": stat_result.st_mtime_ns,
                    "status": "pending",
                    "error_message": None,
                }
            )
    return files, skipped_links


