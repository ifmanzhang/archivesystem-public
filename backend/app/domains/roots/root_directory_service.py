from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

from backend.app.dtos.root import DirectoryListingDto, DirectoryPickDto
from backend.app.core.security import resolve_directory
from backend.app.core.system_utils import windows_roots


def list_directories(*, require_conn: Callable[[], sqlite3.Connection], path: str | None = None) -> DirectoryListingDto:
    require_conn()
    if not path:
        roots = windows_roots()
        return {
            "path": None,
            "parent": None,
            "roots": roots,
            "directories": [{"name": root, "path": root} for root in roots],
        }

    current = Path(path).expanduser().resolve()
    if ".archivesystem" in current.parts:
        raise ValueError("cannot browse internal .archivesystem directories")
    if not current.exists() or not current.is_dir():
        raise ValueError("path is not an existing directory")

    directories = []
    for item in sorted(current.iterdir(), key=lambda value: value.name.lower()):
        if item.name == ".archivesystem":
            continue
        if item.is_dir():
            directories.append({"name": item.name, "path": str(item.resolve())})

    parent = current.parent.resolve()
    parent_path = None if parent == current else str(parent)
    return {
        "path": str(current),
        "parent": parent_path,
        "roots": windows_roots(),
        "directories": directories,
    }


def pick_directory(*, require_conn: Callable[[], sqlite3.Connection], initial_path: str | None = None) -> DirectoryPickDto:
    require_conn()
    initial_dir = ""
    if initial_path:
        candidate = Path(initial_path).expanduser().resolve()
        if ".archivesystem" not in candidate.parts and candidate.exists() and candidate.is_dir():
            initial_dir = str(candidate)

    result = subprocess.run(
        [sys.executable, "-c", _PICK_DIRECTORY_SCRIPT, initial_dir],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_picker_env(),
        timeout=600,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or "Windows folder picker failed to start"
        raise RuntimeError(detail)
    payload = json.loads(result.stdout.strip() or "{}")
    selected = payload.get("path")
    if not selected:
        return {"path": None}
    directory = resolve_directory(selected)
    if ".archivesystem" in directory.parts:
        raise ValueError("cannot select internal .archivesystem directories")
    return {"path": str(directory)}


def _picker_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


_PICK_DIRECTORY_SCRIPT = r"""
import json
import sys
import tkinter as tk
from tkinter import filedialog

initial_dir = sys.argv[1] if len(sys.argv) > 1 else ""
root = tk.Tk()
root.withdraw()
root.attributes("-topmost", True)
options = {"title": "Select ArchiveSystem folder", "mustexist": True}
if initial_dir:
    options["initialdir"] = initial_dir
path = filedialog.askdirectory(**options)
root.destroy()
print(json.dumps({"path": path or None}, ensure_ascii=False))
"""

