from __future__ import annotations

from pathlib import Path
from typing import Callable, TypedDict

from backend.app.core.security import safe_video_proxy_relative_path
from backend.app.domains.video.video_models import VIDEO_PROXY_TYPE


class ResolvedVideoProxy(TypedDict):
    path: Path
    proxy_action: str
    registered: bool


def video_proxy_artifact_path(derived_dir: Path, asset_id: str) -> Path:
    return derived_dir / safe_video_proxy_relative_path(asset_id)


def find_video_proxy_artifact(conn, *, derived_dir: Path, asset_id: str) -> Path | None:
    row = conn.execute(
        """
        SELECT COALESCE(artifact_path, relative_path) AS artifact_path
        FROM derived_artifacts
        WHERE asset_id=? AND artifact_type=?
        ORDER BY updated_at DESC, created_at DESC
        LIMIT 1
        """,
        (asset_id, VIDEO_PROXY_TYPE),
    ).fetchone()
    if not row:
        return None
    path = derived_dir / row["artifact_path"]
    try:
        if path.is_file() and path.stat().st_size > 0:
            return path
    except OSError:
        return None
    return None


def resolve_existing_video_proxy(
    conn,
    *,
    derived_dir: Path,
    asset_id: str,
    find_temp_proxy: Callable[[str], Path | None] | None = None,
) -> ResolvedVideoProxy | None:
    persistent = find_video_proxy_artifact(conn, derived_dir=derived_dir, asset_id=asset_id)
    if persistent is not None:
        return {"path": persistent, "proxy_action": "cached_persistent", "registered": True}
    canonical = video_proxy_artifact_path(derived_dir, asset_id)
    if _proxy_file_is_usable(canonical):
        return {"path": canonical, "proxy_action": "cached_persistent_file", "registered": False}
    if find_temp_proxy is not None:
        temp_proxy = find_temp_proxy(asset_id)
        if _proxy_file_is_usable(temp_proxy):
            return {"path": temp_proxy, "proxy_action": "cached_temp", "registered": True}
    return None


def _proxy_file_is_usable(path: Path | None) -> bool:
    if path is None:
        return False
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def upsert_video_proxy_artifact(
    conn,
    *,
    asset_id: str,
    relative_path: str,
    size_bytes: int,
    generation_method: str,
) -> None:
    artifact_id = f"{asset_id}:asset:{VIDEO_PROXY_TYPE}"
    conn.execute(
        """
        INSERT INTO derived_artifacts(
          artifact_id, asset_id, segment_id, artifact_type, relative_path, artifact_path,
          generation_method, source_content_signature, cache_version, export_policy,
          rebuildable, error_message, encrypted, size_bytes
        )
        VALUES (
          ?, ?, NULL, ?, ?, ?, ?,
          (SELECT content_signature FROM assets WHERE asset_id=?),
          ?, 'rebuildable', 1, NULL, 0, ?
        )
        ON CONFLICT(artifact_id) DO UPDATE SET
          segment_id=NULL,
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
            VIDEO_PROXY_TYPE,
            relative_path,
            relative_path,
            generation_method,
            asset_id,
            generation_method or VIDEO_PROXY_TYPE,
            size_bytes,
        ),
    )


def delete_video_proxy_artifact(conn, *, derived_dir: Path, asset_id: str) -> int:
    rows = conn.execute(
        """
        SELECT artifact_id, COALESCE(artifact_path, relative_path) AS artifact_path
        FROM derived_artifacts
        WHERE asset_id=? AND artifact_type=?
        """,
        (asset_id, VIDEO_PROXY_TYPE),
    ).fetchall()
    removed = 0
    for row in rows:
        path = derived_dir / row["artifact_path"]
        try:
            if path.is_file():
                path.unlink()
                removed += 1
        except OSError:
            pass
        conn.execute("DELETE FROM derived_artifacts WHERE artifact_id=?", (row["artifact_id"],))
    return removed
