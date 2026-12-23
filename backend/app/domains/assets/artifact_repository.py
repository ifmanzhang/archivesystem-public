from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image

from backend.app.core.config import Settings
from backend.app.domains.thumbnails.derivatives import CURRENT_THUMBNAIL_GENERATION_METHODS


def row_value(row: Any, key: str) -> Any:
    try:
        if hasattr(row, "keys") and key not in row.keys():
            return None
        return row[key]
    except Exception:
        return None


class ArtifactRepository:
    def __init__(self, settings: Settings):
        self.settings = settings

    def artifact_path(self, row: Any) -> Path:
        stored_artifact_path = row_value(row, "artifact_path") or row_value(row, "stored_artifact_path")
        relative = (
            row_value(row, "thumbnail_path")
            or row_value(row, "preview_path")
            or row_value(row, "relative_path")
            or row_value(row, "artifact_path")
        )
        if stored_artifact_path:
            return self.settings.derived_dir / stored_artifact_path
        return Path(row["sidecar_path"]) / relative

    def thumbnail_file_is_valid(self, path: Path) -> bool:
        try:
            if not path.is_file() or path.stat().st_size <= 0:
                return False
            with Image.open(path) as image:
                image.verify()
            return True
        except Exception:
            return False

    def thumbnail_artifact_is_readable(self, row: Any) -> bool:
        thumbnail_path = row_value(row, "thumbnail_path")
        if not thumbnail_path:
            return False
        if row_value(row, "generation_method") not in CURRENT_THUMBNAIL_GENERATION_METHODS:
            return False
        return self.thumbnail_file_is_valid(self.artifact_path(row))

    def thumbnail_bytes_from_artifact(self, row: Any) -> bytes | None:
        if not row:
            return None
        try:
            path = self.artifact_path(row)
            if not self.thumbnail_file_is_valid(path):
                return None
            return path.read_bytes()
        except OSError:
            return None

