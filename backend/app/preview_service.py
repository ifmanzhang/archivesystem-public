from __future__ import annotations

from pathlib import Path
import mimetypes
from typing import Any

from backend.app.core.config import Settings
from backend.app.core.errors import NotFoundError
from backend.app.domains.scanner.scanner import full_preview_result, write_full_preview_artifact
from .domains.assets.artifact_repository import ArtifactRepository, row_value
from .dtos.asset import PreviewResultDto
from .image_support import BROWSER_PREVIEW_FORMATS

PUBLIC_PREVIEW_GENERATION_METHODS = {
    "pillow_exif_oriented": "pillow",
    "embedded_preview_exif_oriented": "embedded_preview",
    "embedded_preview_exif_oriented_v2": "embedded_preview",
    "raw_jpeg_matched_preview_v1": "raw_matched_preview",
    "raw_jpeg_matched_preview_v2": "raw_matched_preview",
    "raw_jpeg_matched_preview_v3": "raw_matched_preview",
    "raw_full_decode_oriented": "raw_full_decode",
    "raw_full_decode_camera_oriented_v2": "raw_full_decode",
    "raw_full_decode_explicit_orientation_v3": "raw_full_decode",
    "raw_full_decode_rawpy_orientation_v4": "raw_full_decode",
    "raw_full_decode_rawpy_orientation_v5": "raw_full_decode",
    "raw_full_decode_rawpy_orientation_v6": "raw_full_decode",
}
LEGACY_ORIENTATION_UNAWARE_PREVIEW_METHODS = {
    "pillow",
    "embedded_preview",
    "embedded_preview_exif_oriented",
    "raw_full_decode",
    "raw_full_decode_oriented",
    "raw_full_decode_camera_oriented_v2",
    "raw_full_decode_explicit_orientation_v3",
    "raw_full_decode_rawpy_orientation_v4",
    "raw_full_decode_rawpy_orientation_v5",
    "raw_jpeg_matched_preview_v1",
    "raw_jpeg_matched_preview_v2",
}


def _row_value(row: Any, key: str) -> Any:
    return row_value(row, key)


def public_preview_generation_method(method: str | None) -> str | None:
    return PUBLIC_PREVIEW_GENERATION_METHODS.get(method or "", method)


def cached_full_preview_matches_mode(cached_method: str | None, mode: str) -> bool:
    if cached_method in LEGACY_ORIENTATION_UNAWARE_PREVIEW_METHODS:
        return False
    public_method = public_preview_generation_method(cached_method)
    return mode == "best" or public_method in {"raw_full_decode", "raw_matched_preview"}


def artifact_path(settings: Settings, row: Any) -> Path:
    return ArtifactRepository(settings).artifact_path(row)


def thumbnail_file_is_valid(path: Path) -> bool:
    # Settings is not needed for plain file validation; this thin wrapper preserves
    # the legacy preview_service import path.
    try:
        if not path.is_file() or path.stat().st_size <= 0:
            return False
        from PIL import Image

        with Image.open(path) as image:
            image.verify()
        return True
    except Exception:
        return False


def thumbnail_artifact_is_readable(settings: Settings, row: Any) -> bool:
    return ArtifactRepository(settings).thumbnail_artifact_is_readable(row)


def thumbnail_bytes_from_artifact(settings: Settings, row: Any) -> bytes | None:
    return ArtifactRepository(settings).thumbnail_bytes_from_artifact(row)


def preview_file(settings: Settings, conn, asset_id: str) -> tuple[Path, str] | None:
    artifact = conn.execute(
        """
        SELECT COALESCE(d.artifact_path, d.relative_path) AS preview_path,
               d.artifact_path,
               d.relative_path,
               r.sidecar_path
        FROM derived_artifacts d
        JOIN assets a ON a.asset_id = d.asset_id
        JOIN library_roots r ON r.root_id = a.root_id
        WHERE d.asset_id=? AND d.artifact_type IN ('full_preview', 'full_preview_jpeg') AND r.status='active'
        """,
        (asset_id,),
    ).fetchone()
    if artifact:
        candidate = artifact_path(settings, artifact).resolve()
        if candidate.exists() and candidate.is_file():
            return candidate, "image/jpeg"

    row = conn.execute(
        """
        SELECT a.relative_path, a.file_format, a.media_type, r.root_path
        FROM assets a
        JOIN library_roots r ON r.root_id = a.root_id
        WHERE a.asset_id=? AND r.status='active'
        """,
        (asset_id,),
    ).fetchone()
    if not row:
        raise NotFoundError("素材不存在")
    if row["media_type"] != "image":
        return None
    if row["file_format"] not in BROWSER_PREVIEW_FORMATS:
        return None

    root_path = Path(row["root_path"]).resolve()
    file_path = (root_path / row["relative_path"]).resolve()
    if root_path != file_path and root_path not in file_path.parents:
        raise ValueError("素材路径越过库根目录")
    if ".archivesystem" in file_path.parts:
        raise ValueError("禁止预览 .archivesystem 内部派生文件")
    if not file_path.exists() or not file_path.is_file():
        raise NotFoundError("原始文件不存在")

    media_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
    return file_path, media_type
def ensure_full_preview(settings: Settings, conn, asset_id: str, *, mode: str = "best") -> PreviewResultDto:
    if mode not in {"best", "raw_full_decode"}:
        raise ValueError("unsupported full preview mode")

    artifact = conn.execute(
        """
        SELECT COALESCE(d.artifact_path, d.relative_path) AS preview_path,
               d.artifact_path,
               d.relative_path,
               d.size_bytes,
               d.generation_method,
               d.width,
               d.height,
               r.sidecar_path
        FROM derived_artifacts d
        JOIN assets a ON a.asset_id = d.asset_id
        JOIN library_roots r ON r.root_id = a.root_id
        WHERE d.asset_id=? AND d.artifact_type IN ('full_preview', 'full_preview_jpeg') AND r.status='active'
        """,
        (asset_id,),
    ).fetchone()
    if artifact:
        candidate = artifact_path(settings, artifact).resolve()
        cached_method = artifact.get("generation_method")
        cache_matches_mode = cached_full_preview_matches_mode(cached_method, mode)
        if cache_matches_mode and candidate.exists() and candidate.is_file():
            return {
                "asset_id": asset_id,
                "status": "ready",
                "artifact_type": "full_preview",
                "size_bytes": candidate.stat().st_size,
                "generation_method": public_preview_generation_method(cached_method),
                "width": artifact.get("width"),
                "height": artifact.get("height"),
                "cached": True,
            }

    row = conn.execute(
        """
        SELECT a.asset_id, a.relative_path, a.media_type, r.root_path, r.sidecar_path
        FROM assets a
        JOIN library_roots r ON r.root_id = a.root_id
        WHERE a.asset_id=? AND r.status='active'
        """,
        (asset_id,),
    ).fetchone()
    if not row:
        raise NotFoundError("asset not found")
    if row["media_type"] != "image":
        raise ValueError("full preview is only available for image assets")

    root_path = Path(row["root_path"]).resolve()
    file_path = (root_path / row["relative_path"]).resolve()
    if root_path != file_path and root_path not in file_path.parents:
        raise ValueError("asset path escapes library root")
    if ".archivesystem" in file_path.parts:
        raise ValueError("refusing to read .archivesystem as source media")
    if not file_path.exists() or not file_path.is_file():
        raise NotFoundError("source file is missing")

    preview = full_preview_result(
        file_path,
        raw_full_decode_fallback=settings.raw_full_decode_fallback,
        force_raw_full_decode=(mode == "raw_full_decode"),
    )
    if preview is None:
        conn.execute(
            """
            UPDATE assets
            SET scan_error=?, updated_at=CURRENT_TIMESTAMP
            WHERE asset_id=?
            """,
            ("Full preview generation failed", asset_id),
        )
        conn.commit()
        return {
            "asset_id": asset_id,
            "status": "failed",
            "artifact_type": "full_preview_jpeg",
            "error": "Full preview generation failed",
        }

    relative_path = write_full_preview_artifact(
        conn,
        asset_id,
        preview.data,
        settings.derived_dir,
        generation_method=preview.generation_method,
        width=preview.width,
        height=preview.height,
    )
    conn.execute(
        """
        UPDATE assets
        SET scan_error=CASE WHEN scan_status='failed' THEN scan_error ELSE NULL END,
            updated_at=CURRENT_TIMESTAMP
        WHERE asset_id=?
        """,
        (asset_id,),
    )
    conn.commit()
    return {
        "asset_id": asset_id,
        "status": "ready",
        "artifact_type": "full_preview",
        "relative_path": relative_path,
        "size_bytes": len(preview.data),
        "generation_method": public_preview_generation_method(preview.generation_method),
        "width": preview.width,
        "height": preview.height,
        "cached": False,
    }
