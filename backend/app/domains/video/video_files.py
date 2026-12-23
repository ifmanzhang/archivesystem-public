from __future__ import annotations

import shutil
import mimetypes
from pathlib import Path
from typing import Any

from backend.app.core.errors import NotFoundError
from backend.app.domains.video.video_dtos import VideoAssetRow


def asset_source_path(root_path: Path, asset: VideoAssetRow) -> Path:
    source_path = (root_path / asset["relative_path"]).resolve()
    if root_path != source_path and root_path not in source_path.parents:
        raise ValueError("video path escapes library root")
    if not source_path.is_file():
        raise FileNotFoundError("video file is missing")
    return source_path


def video_proxy_path(temp_dir: Path, job_id: str, asset_id: str) -> Path:
    return temp_dir / "video_proxies" / job_id / f"asset_{asset_id}.mp4"


def find_temp_video_proxy(temp_dir: Path, asset_id: str) -> Path | None:
    temp_root = temp_dir / "video_proxies"
    if not temp_root.exists():
        return None
    candidates = [path for path in temp_root.glob(f"*/asset_{asset_id}.mp4") if path.is_file()]
    if not candidates:
        return None
    return max(candidates, key=lambda path: path.stat().st_mtime_ns)


def delete_temp_video_proxies_for_asset(temp_dir: Path, asset_id: str) -> int:
    temp_root = temp_dir / "video_proxies"
    if not temp_root.exists():
        return 0
    removed = 0
    for path in list(temp_root.glob(f"*/asset_{asset_id}.mp4")):
        try:
            path.unlink()
            removed += 1
        except OSError:
            continue
        try:
            path.parent.rmdir()
        except OSError:
            pass
    return removed


def cleanup_temp_video_proxies(temp_dir: Path) -> int:
    removed = 0
    for temp_root in (temp_dir / "video_proxies", temp_dir / "video_proxy_work"):
        if not temp_root.exists():
            continue
        for child in temp_root.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
                removed += 1
    return removed


def video_artifact_file(
    conn,
    *,
    artifact_path,
    asset_id: str,
    artifact_type: str,
    media_type: str,
    segment_id: str | None = None,
) -> tuple[Path, str] | None:
    params: list[Any] = [asset_id, artifact_type]
    segment_clause = ""
    if segment_id:
        segment_clause = "AND d.segment_id=?"
        params.append(segment_id)
    row = conn.execute(
        f"""
        SELECT COALESCE(d.artifact_path, d.relative_path) AS artifact_path,
               d.artifact_path AS stored_artifact_path,
               d.relative_path,
               r.sidecar_path
        FROM derived_artifacts d
        JOIN assets a ON a.asset_id=d.asset_id
        JOIN library_roots r ON r.root_id=a.root_id
        WHERE d.asset_id=?
          AND d.artifact_type=?
          AND r.status='active'
          {segment_clause}
        ORDER BY d.created_at ASC
        LIMIT 1
        """,
        params,
    ).fetchone()
    if not row:
        return None
    path = artifact_path(row)
    if not path.is_file():
        return None
    return path, media_type


def video_stream_file(conn, asset_id: str) -> tuple[Path, str]:
    row = conn.execute(
        """
        SELECT a.relative_path, a.media_type, r.root_path
        FROM assets a
        JOIN library_roots r ON r.root_id=a.root_id
        WHERE a.asset_id=? AND a.media_type='video' AND a.file_status='online' AND r.status='active'
        """,
        (asset_id,),
    ).fetchone()
    if not row:
        raise NotFoundError("video asset not found")
    root_path = Path(row["root_path"]).resolve()
    file_path = (root_path / row["relative_path"]).resolve()
    if root_path != file_path and root_path not in file_path.parents:
        raise ValueError("video path escapes library root")
    if not file_path.is_file():
        raise NotFoundError("video file is missing")
    media_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
    return file_path, media_type
