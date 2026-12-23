from __future__ import annotations

import os
from pathlib import Path

from backend.app.domains.copy_verify.copy_verify_hashing import CHUNK_SIZE, make_hasher
from backend.app.domains.copy_verify.copy_verify_paths import TMP_SUFFIX, is_link_path, is_relative_path_safe
from backend.app.domains.copy_verify.copy_verify_types import CopyVerifyResult



def hash_file(path: Path, algorithm: str) -> str:
    hasher = make_hasher(algorithm)
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def copy_and_verify_file(
    *,
    source_root: Path,
    destination_root: Path,
    relative_path: str,
    source_relative_path: str | None = None,
    expected_size: int,
    expected_mtime_ns: int,
    algorithm: str,
    progress_callback,
) -> CopyVerifyResult:
    source_relative_path = source_relative_path or relative_path
    if not is_relative_path_safe(relative_path) or not is_relative_path_safe(source_relative_path):
        return {"status": "skipped_unsupported", "error_message": "Unsafe relative path"}

    source_path = (source_root / Path(source_relative_path)).resolve()
    destination_path = (destination_root / Path(relative_path)).resolve()
    tmp_path = destination_path.with_name(destination_path.name + TMP_SUFFIX)

    try:
        source_path.relative_to(source_root.resolve())
        destination_path.relative_to(destination_root.resolve())
    except ValueError:
        return {"status": "skipped_unsupported", "error_message": "Path escapes copy root"}

    if ".archivesystem" in source_path.parts:
        return {"status": "skipped_unsupported", "error_message": "Sidecar source path skipped"}
    if is_link_path(source_path):
        return {"status": "skipped_link", "error_message": "Link skipped"}
    if destination_path.exists():
        return {"status": "conflict", "error_message": "Destination file already exists"}

    hasher = make_hasher(algorithm)
    bytes_copied = 0
    try:
        before = source_path.stat(follow_symlinks=False)
        if before.st_size != expected_size or before.st_mtime_ns != expected_mtime_ns:
            return {"status": "source_changed", "error_message": "Source changed before copy"}
    except OSError as exc:
        return {"status": "read_error", "error_message": str(exc)}

    try:
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        if tmp_path.exists():
            tmp_path.unlink()
        with source_path.open("rb") as source, tmp_path.open("wb") as destination:
            for chunk in iter(lambda: source.read(CHUNK_SIZE), b""):
                hasher.update(chunk)
                destination.write(chunk)
                bytes_copied += len(chunk)
                progress_callback(bytes_copied)
            destination.flush()
            os.fsync(destination.fileno())
    except OSError as exc:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        status = "read_error" if "source" in locals() and bytes_copied == 0 else "write_error"
        return {"status": status, "error_message": str(exc), "bytes_copied": bytes_copied}

    try:
        after = source_path.stat(follow_symlinks=False)
    except OSError as exc:
        return {"status": "read_error", "error_message": str(exc), "bytes_copied": bytes_copied}
    if after.st_size != expected_size or after.st_mtime_ns != expected_mtime_ns:
        return {
            "status": "source_changed",
            "source_hash": hasher.hexdigest(),
            "error_message": "Source changed during copy",
            "bytes_copied": bytes_copied,
        }

    source_hash = hasher.hexdigest()
    try:
        destination_hash = hash_file(tmp_path, algorithm)
    except OSError as exc:
        return {
            "status": "read_error",
            "source_hash": source_hash,
            "error_message": str(exc),
            "bytes_copied": bytes_copied,
        }
    if source_hash != destination_hash:
        return {
            "status": "hash_mismatch",
            "source_hash": source_hash,
            "destination_hash": destination_hash,
            "error_message": "Checksum mismatch",
            "bytes_copied": bytes_copied,
        }

    if destination_path.exists():
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        return {
            "status": "conflict",
            "source_hash": source_hash,
            "destination_hash": destination_hash,
            "error_message": "Destination file appeared before final rename",
            "bytes_copied": bytes_copied,
        }

    try:
        os.rename(tmp_path, destination_path)
        final = destination_path.stat()
    except OSError as exc:
        return {
            "status": "write_error",
            "source_hash": source_hash,
            "destination_hash": destination_hash,
            "error_message": str(exc),
            "bytes_copied": bytes_copied,
        }
    if final.st_size != expected_size:
        return {
            "status": "hash_mismatch",
            "source_hash": source_hash,
            "destination_hash": destination_hash,
            "error_message": "Final size changed after rename",
            "bytes_copied": bytes_copied,
        }

    return {
        "status": "verified",
        "source_hash": source_hash,
        "destination_hash": destination_hash,
        "bytes_copied": bytes_copied,
        "error_message": None,
    }



