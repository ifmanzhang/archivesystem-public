from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any, Callable

from backend.app.domains.assets.asset_repository import AssetRepository
from backend.app.domains.assets.adjustments import (
    adjusted_preview_file as adjusted_preview_artifact_file,
    get_asset_adjustments as get_asset_adjustments_record,
    render_adjusted_preview as render_adjusted_preview_artifact,
    reset_asset_adjustments as reset_asset_adjustments_record,
    save_asset_adjustments as save_asset_adjustments_record,
)
from backend.app.domains.assets.catalog_service import replace_asset_tags
from backend.app.core.config import Settings
from backend.app.dtos.asset import AssetAdjustmentRecord, AssetPublic, ImageAdjustmentParams, PreviewResultDto
from backend.app.embedding_repository import EmbeddingRepository
from backend.app.core.errors import NotFoundError
from backend.app.preview_service import (
    artifact_path as preview_artifact_path,
    ensure_full_preview as ensure_full_preview_artifact,
    preview_file as preview_asset_file,
    thumbnail_artifact_is_readable as preview_thumbnail_artifact_is_readable,
    thumbnail_bytes_from_artifact as preview_thumbnail_bytes_from_artifact,
    thumbnail_file_is_valid as preview_thumbnail_file_is_valid,
)
from backend.app.media_types import RAW_EXTENSIONS
from backend.app.domains.thumbnails.derivatives import CURRENT_THUMBNAIL_GENERATION_METHODS
from backend.app.domains.video.video import VIDEO_KEYFRAME_SEGMENT


ASSET_STATUS_QUERY_BATCH_SIZE = 256


def _row_value(row: Any, key: str, default: Any = None) -> Any:
    try:
        if hasattr(row, "keys") and key not in row.keys():
            return default
        result = row[key]
    except Exception:
        return default
    return default if result is None else result


def _unique_asset_ids(rows: list[Any], *, media_type: str) -> list[str]:
    output: list[str] = []
    seen: set[str] = set()
    for row in rows:
        if _row_value(row, "media_type") != media_type:
            continue
        asset_id = str(_row_value(row, "asset_id") or "")
        if not asset_id or asset_id in seen:
            continue
        seen.add(asset_id)
        output.append(asset_id)
    return output


def _batches(values: list[str], *, size: int = ASSET_STATUS_QUERY_BATCH_SIZE):
    safe_size = max(1, int(size))
    for start in range(0, len(values), safe_size):
        yield values[start : start + safe_size]


class AssetService:
    def __init__(
        self,
        *,
        settings: Settings,
        lock: threading.RLock,
        require_conn: Callable[[], sqlite3.Connection],
        read_conn: Callable[[], sqlite3.Connection],
        embedder,
    ):
        self.settings = settings
        self._lock = lock
        self.require_conn = require_conn
        self._read_conn = read_conn
        self.embedder = embedder

    def get_asset(self, asset_id: str) -> AssetPublic:
        conn = self._read_conn()
        try:
            repository = AssetRepository(conn)
            row = repository.active_asset_with_root(asset_id)
            if not row:
                raise NotFoundError("asset not found")
            asset = self.public_asset(row, conn=conn)
            asset["tags"] = repository.asset_tags(asset_id)
            asset["metadata"] = repository.asset_metadata(asset_id)
            asset["segments"] = repository.asset_segments(asset_id)
            return asset
        finally:
            conn.close()

    def read_thumbnail(self, asset_id: str) -> bytes | None:
        conn = self._read_conn()
        try:
            row = AssetRepository(conn).thumbnail_artifact(asset_id)
        finally:
            conn.close()
        if not row:
            return None
        return preview_thumbnail_bytes_from_artifact(self.settings, row)

    def thumbnail_artifact_is_readable(self, row) -> bool:
        return preview_thumbnail_artifact_is_readable(self.settings, row)

    def artifact_path(self, row) -> Path:
        return preview_artifact_path(self.settings, row)

    def thumbnail_file_is_valid(self, path: Path) -> bool:
        return preview_thumbnail_file_is_valid(path)

    def delete_invalid_thumbnail_artifacts(self, root_id: str, *, folder_path: str | None = None) -> int:
        conn = self.require_conn()
        rows = AssetRepository(conn).thumbnail_artifacts_for_root(root_id, folder_path=folder_path)
        invalid_ids = [row["artifact_id"] for row in rows if not self.thumbnail_artifact_is_readable(row)]
        if invalid_ids:
            conn.executemany("DELETE FROM derived_artifacts WHERE artifact_id=?", [(artifact_id,) for artifact_id in invalid_ids])
            conn.commit()
        return len(invalid_ids)

    def delete_thumbnail_artifacts(self, root_id: str, *, folder_path: str | None = None) -> int:
        conn = self.require_conn()
        rows = AssetRepository(conn).thumbnail_artifacts_for_root(root_id, folder_path=folder_path)
        if rows:
            conn.executemany("DELETE FROM derived_artifacts WHERE artifact_id=?", [(row["artifact_id"],) for row in rows])
            conn.commit()
        return len(rows)

    def preview_file(self, asset_id: str) -> tuple[Path, str] | None:
        return preview_asset_file(self.settings, self.require_conn(), asset_id)

    def ensure_full_preview(self, asset_id: str, *, mode: str = "best") -> PreviewResultDto:
        with self._lock:
            return ensure_full_preview_artifact(self.settings, self.require_conn(), asset_id, mode=mode)

    def get_adjustments(self, asset_id: str) -> AssetAdjustmentRecord:
        return get_asset_adjustments_record(self.require_conn(), asset_id, self.settings)

    def save_adjustments(self, asset_id: str, adjustments: ImageAdjustmentParams) -> AssetAdjustmentRecord:
        with self._lock:
            return save_asset_adjustments_record(self.require_conn(), asset_id, adjustments, self.settings)

    def reset_adjustments(self, asset_id: str) -> AssetAdjustmentRecord:
        with self._lock:
            return reset_asset_adjustments_record(self.require_conn(), self.settings, asset_id)

    def render_adjusted_preview(self, asset_id: str, adjustments: ImageAdjustmentParams | None = None) -> PreviewResultDto:
        with self._lock:
            return render_adjusted_preview_artifact(self.settings, self.require_conn(), asset_id, adjustments)

    def adjusted_preview_file(self, asset_id: str) -> tuple[Path, str] | None:
        return adjusted_preview_artifact_file(self.settings, self.require_conn(), asset_id)

    def set_tags(self, asset_id: str, tags: list[str]) -> AssetPublic:
        with self._lock:
            conn = self.require_conn()
            replace_asset_tags(conn, asset_id, tags)
            conn.commit()
        return self.get_asset(asset_id)

    def public_asset(self, row, *, conn: sqlite3.Connection | None = None) -> AssetPublic:
        status_conn = conn or self.require_conn()
        asset_id = _row_value(row, "asset_id")
        media_type = _row_value(row, "media_type")
        embedding_status = (
            self.video_embedding_status(asset_id, conn=status_conn)
            if media_type == "video"
            else self.embedding_status(asset_id, _row_value(row, "content_signature", ""), conn=status_conn)
        )
        return self._public_asset_payload(
            row,
            thumbnail_status=self.thumbnail_status(asset_id, media_type, conn=status_conn),
            embedding_status=embedding_status,
        )

    def public_assets(self, rows, *, conn: sqlite3.Connection | None = None) -> list[AssetPublic]:
        """Serialize assets while resolving derived/embedding statuses in SQL batches."""

        materialized = list(rows)
        if not materialized:
            return []
        status_conn = conn or self.require_conn()
        thumbnail_statuses = self._thumbnail_statuses(materialized, conn=status_conn)
        embedding_statuses = self._embedding_statuses(materialized, conn=status_conn)
        return [
            self._public_asset_payload(
                row,
                thumbnail_status=thumbnail_statuses.get(str(_row_value(row, "asset_id"))),
                embedding_status=embedding_statuses.get(str(_row_value(row, "asset_id")), "missing"),
            )
            for row in materialized
        ]

    def _public_asset_payload(
        self,
        row,
        *,
        thumbnail_status: str | None,
        embedding_status: str,
    ) -> AssetPublic:
        asset_id = _row_value(row, "asset_id")
        media_type = _row_value(row, "media_type")
        return {
            "asset_id": asset_id,
            "root_id": _row_value(row, "root_id"),
            "root_name": _row_value(row, "root_name"),
            "relative_path": _row_value(row, "relative_path"),
            "size_bytes": _row_value(row, "size_bytes"),
            "mtime_ns": _row_value(row, "mtime_ns"),
            "file_format": _row_value(row, "file_format"),
            "media_type": media_type,
            "is_raw": f".{str(_row_value(row, 'file_format', '')).lower()}" in RAW_EXTENSIONS,
            "camera_make": _row_value(row, "camera_make"),
            "camera_model": _row_value(row, "camera_model"),
            "lens_model": _row_value(row, "lens_model"),
            "shot_at": _row_value(row, "shot_at"),
            "scan_status": _row_value(row, "scan_status"),
            "scan_error": _row_value(row, "scan_error"),
            "file_status": _row_value(row, "file_status", "online"),
            "updated_at": _row_value(row, "updated_at"),
            "thumbnail_status": thumbnail_status,
            "embedding_status": embedding_status,
            "embedding_model_id": self.embedder.model_id if embedding_status == "indexed" else None,
        }

    def _thumbnail_statuses(self, rows: list[Any], *, conn: sqlite3.Connection) -> dict[str, str | None]:
        image_ids = _unique_asset_ids(rows, media_type="image")
        video_ids = _unique_asset_ids(rows, media_type="video")
        statuses: dict[str, str | None] = {
            str(_row_value(row, "asset_id")): None
            for row in rows
            if str(_row_value(row, "asset_id"))
        }
        for asset_id in [*image_ids, *video_ids]:
            statuses[asset_id] = "missing"

        current_methods = sorted(CURRENT_THUMBNAIL_GENERATION_METHODS)
        if current_methods:
            method_placeholders = ",".join("?" for _method in current_methods)
            for batch in _batches(image_ids):
                placeholders = ",".join("?" for _asset_id in batch)
                ready = conn.execute(
                    f"""
                    SELECT DISTINCT asset_id
                    FROM derived_artifacts
                    WHERE asset_id IN ({placeholders})
                      AND artifact_type IN ('thumbnail', 'thumbnail_jpeg')
                      AND COALESCE(generation_method, '') IN ({method_placeholders})
                    """,
                    [*batch, *current_methods],
                ).fetchall()
                for row in ready:
                    statuses[str(row["asset_id"])] = "ready"

        for batch in _batches(video_ids):
            placeholders = ",".join("?" for _asset_id in batch)
            ready = conn.execute(
                f"""
                SELECT DISTINCT asset_id
                FROM derived_artifacts
                WHERE asset_id IN ({placeholders})
                  AND artifact_type='video_keyframe'
                """,
                batch,
            ).fetchall()
            for row in ready:
                statuses[str(row["asset_id"])] = "ready"
        return statuses

    def _embedding_statuses(self, rows: list[Any], *, conn: sqlite3.Connection) -> dict[str, str]:
        statuses = {
            str(_row_value(row, "asset_id")): "missing"
            for row in rows
            if str(_row_value(row, "asset_id"))
        }
        image_signatures = {
            str(_row_value(row, "asset_id")): str(_row_value(row, "content_signature", ""))
            for row in rows
            if _row_value(row, "media_type") != "video"
            and str(_row_value(row, "asset_id"))
            and str(_row_value(row, "content_signature", ""))
        }
        for batch in _batches(list(image_signatures)):
            placeholders = ",".join("?" for _asset_id in batch)
            indexed = conn.execute(
                f"""
                SELECT asset_id, content_signature
                FROM embeddings
                WHERE asset_id IN ({placeholders})
                  AND model_id=?
                  AND qdrant_collection=?
                  AND status='active'
                """,
                [*batch, self.embedder.model_id, self.settings.qdrant_collection],
            ).fetchall()
            for row in indexed:
                asset_id = str(row["asset_id"])
                if str(row["content_signature"] or "") == image_signatures.get(asset_id):
                    statuses[asset_id] = "indexed"

        video_ids = _unique_asset_ids(rows, media_type="video")
        for batch in _batches(video_ids):
            placeholders = ",".join("?" for _asset_id in batch)
            indexed = conn.execute(
                f"""
                SELECT DISTINCT e.asset_id
                FROM embeddings e
                JOIN segments s ON s.segment_id=e.segment_id
                WHERE e.asset_id IN ({placeholders})
                  AND e.model_id=?
                  AND e.qdrant_collection=?
                  AND e.status='active'
                  AND s.segment_type=?
                  AND s.status='active'
                """,
                [*batch, self.embedder.model_id, self.settings.qdrant_collection, VIDEO_KEYFRAME_SEGMENT],
            ).fetchall()
            for row in indexed:
                statuses[str(row["asset_id"])] = "indexed"
        return statuses

    def thumbnail_status(self, asset_id: str, media_type: str | None, *, conn: sqlite3.Connection | None = None) -> str | None:
        if not asset_id or media_type not in {"image", "video"}:
            return None
        artifact_types = ("thumbnail", "thumbnail_jpeg") if media_type == "image" else ("video_keyframe",)
        placeholders = ",".join("?" for _ in artifact_types)
        method_clause = ""
        params = [str(asset_id), *artifact_types]
        if media_type == "image":
            current_methods = sorted(CURRENT_THUMBNAIL_GENERATION_METHODS)
            method_placeholders = ",".join("?" for _ in current_methods)
            method_clause = f"AND COALESCE(generation_method, '') IN ({method_placeholders})"
            params.extend(current_methods)
        status_conn = conn or self.require_conn()
        row = status_conn.execute(
            f"""
            SELECT 1
            FROM derived_artifacts
            WHERE asset_id=?
              AND artifact_type IN ({placeholders})
              {method_clause}
            LIMIT 1
            """,
            params,
        ).fetchone()
        return "ready" if row else "missing"

    def embedding_status(self, asset_id: str, content_signature: str, *, conn: sqlite3.Connection | None = None) -> str:
        if not asset_id or not content_signature:
            return "missing"
        status_conn = conn or self.require_conn()
        exists = EmbeddingRepository(status_conn).active_image_embedding_exists(
            asset_id=str(asset_id),
            model_id=self.embedder.model_id,
            qdrant_collection=self.settings.qdrant_collection,
            content_signature=str(content_signature),
        )
        return "indexed" if exists else "missing"

    def video_embedding_status(self, asset_id: str, *, conn: sqlite3.Connection | None = None) -> str:
        if not asset_id:
            return "missing"
        status_conn = conn or self.require_conn()
        exists = EmbeddingRepository(status_conn).active_video_keyframe_embedding_exists(
            asset_id=str(asset_id),
            model_id=self.embedder.model_id,
            qdrant_collection=self.settings.qdrant_collection,
            segment_type=VIDEO_KEYFRAME_SEGMENT,
        )
        return "indexed" if exists else "missing"
