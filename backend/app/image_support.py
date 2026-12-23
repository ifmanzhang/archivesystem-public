from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image


HEIF_EXTENSIONS = {".heic", ".heif"}

PIL_IMAGE_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".tif",
    ".tiff",
    ".webp",
    ".bmp",
    ".gif",
    ".avif",
    ".heic",
    ".heif",
}

BROWSER_PREVIEW_FORMATS = {"jpg", "jpeg", "png", "webp", "gif", "avif", "bmp"}

_heif_opener_attempted = False


def can_browser_preview(file_format: str | None) -> bool:
    return (file_format or "").lower().lstrip(".") in BROWSER_PREVIEW_FORMATS


def register_optional_pillow_openers(path: Path | None = None) -> None:
    """Register optional Pillow decoders without making them hard runtime requirements."""
    global _heif_opener_attempted
    if _heif_opener_attempted:
        return
    if path is not None and path.suffix.lower() not in HEIF_EXTENSIONS:
        return
    _heif_opener_attempted = True
    try:
        from pillow_heif import register_heif_opener  # type: ignore

        register_heif_opener()
    except Exception:
        return


def open_pillow_image(path: Path) -> Any:
    register_optional_pillow_openers(path)
    return Image.open(path)
