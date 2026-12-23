from __future__ import annotations

from pathlib import Path
import os
import shutil
import subprocess
from typing import Any


SEVENZIP_COMMAND_NAMES = ("7z", "7zz", "7za")


def resolve_7zip_status(*, configured_path: Path | None = None, repo_root: Path | None = None) -> dict[str, Any]:
    candidate = _first_7zip_candidate(configured_path=configured_path, repo_root=repo_root)
    if not candidate:
        return {
            "available": False,
            "path": None,
            "source": "missing",
            "version": None,
            "error": "7zip executable was not found",
        }
    path, source = candidate
    status: dict[str, Any] = {
        "available": False,
        "path": str(path),
        "source": source,
        "version": None,
        "error": None,
    }
    if not path.exists() and source != "path":
        status["error"] = "7zip executable does not exist"
        return status
    try:
        completed = subprocess.run(
            [str(path), "i"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=5,
            check=False,
        )
    except Exception as exc:
        status["error"] = str(exc)
        return status
    if completed.returncode != 0:
        status["error"] = (completed.stderr or completed.stdout or "7zip version check failed").strip()
        return status
    status["available"] = True
    status["version"] = _parse_7zip_version(completed.stdout)
    return status


def sevenzip_archive_command(
    *,
    executable: str | Path,
    archive_path: str | Path,
    encrypted: bool = False,
    password: str | None = None,
) -> list[str]:
    command = [
        str(executable),
        "a",
        "-t7z",
        "-m0=lzma2",
        "-mx=7",
        "-ms=on",
        str(archive_path),
        ".",
    ]
    if encrypted:
        if not password:
            raise ValueError("7zip encryption requires an application key")
        command.insert(-2, f"-p{password}")
        command.insert(-2, "-mhe=on")
    return command


def sevenzip_extract_stdout_command(*, executable: str | Path, archive_path: str | Path, member: str) -> list[str]:
    return [str(executable), "x", "-so", str(archive_path), member]


def application_archive_key() -> str | None:
    value = os.getenv("ARCHIVE_APP_KEY", "").strip()
    return value or None


def _first_7zip_candidate(*, configured_path: Path | None, repo_root: Path | None) -> tuple[Path, str] | None:
    if configured_path:
        return configured_path.resolve(), "env"
    if repo_root:
        tool_dir = repo_root / "tools" / "7zip"
        for name in ("7z.exe", "7zz.exe", "7za.exe", "7z", "7zz", "7za"):
            candidate = tool_dir / name
            if candidate.exists():
                return candidate.resolve(), "project"
    for command_name in SEVENZIP_COMMAND_NAMES:
        discovered = shutil.which(command_name)
        if discovered:
            return Path(discovered).resolve(), "path"
    return None


def _parse_7zip_version(stdout: str) -> str | None:
    for line in stdout.splitlines():
        stripped = line.strip()
        if stripped.startswith("7-Zip") or stripped.startswith("7z"):
            return stripped
    return stdout.splitlines()[0].strip() if stdout.splitlines() else None


__all__ = [
    "application_archive_key",
    "resolve_7zip_status",
    "sevenzip_archive_command",
    "sevenzip_extract_stdout_command",
]
