from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Callable

from backend.app.core.ids import new_id
from backend.app.core.security import safe_artifact_relative_path


def write_thumbnail_artifact(
    conn,
    asset_id: str,
    thumbnail: bytes,
    sidecar_path: Path,
    *,
    is_valid_jpeg: Callable[[bytes], bool],
    commit: bool = True,
    generation_method: str | None = None,
) -> str:
    if not is_valid_jpeg(thumbnail):
        raise ValueError("Generated thumbnail is not a valid JPEG")
    relative_path = safe_artifact_relative_path(asset_id, "jpg")
    target = sidecar_path / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_target = target.with_name(f"{target.name}.{new_id()}.tmp")
    try:
        tmp_target.write_bytes(thumbnail)
        os.replace(tmp_target, target)
    finally:
        try:
            if tmp_target.exists():
                tmp_target.unlink()
        except OSError:
            pass
    artifact_id = hashlib.sha256(f"{asset_id}:thumbnail".encode("utf-8")).hexdigest()
    conn.execute(
        """
        INSERT INTO derived_artifacts(
          artifact_id, asset_id, artifact_type, relative_path, artifact_path,
          generation_method, source_content_signature, cache_version, export_policy,
          rebuildable, error_message, encrypted, size_bytes
        )
        VALUES (
          ?, ?, 'thumbnail', ?, ?, ?,
          (SELECT content_signature FROM assets WHERE asset_id=?),
          ?, 'rebuildable', 1, NULL, 0, ?
        )
        ON CONFLICT(artifact_id) DO UPDATE SET
          relative_path=excluded.relative_path,
          artifact_path=excluded.artifact_path,
          generation_method=excluded.generation_method,
          source_content_signature=excluded.source_content_signature,
          cache_version=excluded.cache_version,
          export_policy=excluded.export_policy,
          rebuildable=excluded.rebuildable,
          error_message=NULL,
          encrypted=0,
          size_bytes=excluded.size_bytes,
          updated_at=CURRENT_TIMESTAMP
        """,
        (
            artifact_id,
            asset_id,
            relative_path,
            relative_path,
            generation_method,
            asset_id,
            generation_method or "thumbnail",
            len(thumbnail),
        ),
    )
    if commit:
        conn.commit()
    return relative_path


def thumbnail_missing(conn, asset_id: str) -> bool:
    row = conn.execute(
        """
        SELECT 1
        FROM derived_artifacts
        WHERE asset_id=? AND artifact_type IN ('thumbnail', 'thumbnail_jpeg')
        """,
        (asset_id,),
    ).fetchone()
    return row is None
