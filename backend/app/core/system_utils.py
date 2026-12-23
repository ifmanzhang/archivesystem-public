from __future__ import annotations

from pathlib import Path
import sqlite3
import string

from backend.app.domains.copy_verify.copy_verify import CHUNK_SIZE, make_hasher


def windows_roots() -> list[str]:
    if not is_windows():
        return [str(Path.home().anchor or "/")]
    roots = []
    for letter in string.ascii_uppercase:
        root = f"{letter}:\\"
        if Path(root).exists():
            roots.append(root)
    return roots


def is_windows() -> bool:
    return Path.cwd().anchor.endswith("\\")


def relative_to_anchor(anchor: Path, candidate: Path) -> str:
    resolved_anchor = anchor.resolve()
    resolved_candidate = candidate.resolve()
    try:
        return resolved_candidate.relative_to(resolved_anchor).as_posix()
    except ValueError:
        return candidate.name


def file_hash(path: Path, algorithm: str) -> str:
    hasher = make_hasher(algorithm)
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(CHUNK_SIZE)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def delete_sidecar_file(sidecar_path: Path, relative_path: str) -> None:
    base = sidecar_path.resolve()
    target = (base / relative_path).resolve()
    if base != target and base not in target.parents:
        return
    if not target.exists() or not target.is_file():
        return
    try:
        target.unlink()
    except OSError:
        return
    parent = target.parent
    while parent != base and base in parent.parents:
        try:
            parent.rmdir()
        except OSError:
            break
        parent = parent.parent


def is_database_locked(exc: sqlite3.OperationalError) -> bool:
    return "database is locked" in str(exc).lower() or "database table is locked" in str(exc).lower()


def is_transient_sqlite_error(exc: sqlite3.OperationalError) -> bool:
    message = str(exc).lower()
    return (
        is_database_locked(exc)
        or "another row available" in message
        or "no more rows available" in message
        or "database is busy" in message
    )
