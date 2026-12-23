from __future__ import annotations

from pathlib import Path


RAW_EXTENSIONS = {
    ".arw",
    ".srf",
    ".sr2",
    ".dng",
    ".cr2",
    ".cr3",
    ".nef",
    ".raf",
    ".orf",
    ".rw2",
    ".rwl",
    ".pef",
    ".srw",
}
JPEG_EXTENSIONS = {".jpg", ".jpeg"}
IMAGE_EXTENSIONS = {
    *JPEG_EXTENSIONS,
    ".png",
    ".tif",
    ".tiff",
    ".webp",
    ".bmp",
    ".gif",
    ".avif",
    ".heic",
    ".heif",
} | RAW_EXTENSIONS
VIDEO_EXTENSIONS = {".mov", ".mp4", ".m4v", ".mxf", ".avi", ".mkv", ".mts", ".m2ts"}
AUDIO_EXTENSIONS = {".wav", ".bwf", ".mp3", ".aac", ".flac", ".aif", ".aiff", ".m4a"}
IGNORED_SYSTEM_FILENAMES = {".ds_store", "thumbs.db", "desktop.ini"}
IGNORED_SYSTEM_DIRNAMES = {"__macosx"}


def is_ignored_filesystem_entry(path: Path) -> bool:
    name = path.name
    lowered = name.lower()
    return name.startswith("._") or lowered in IGNORED_SYSTEM_FILENAMES or lowered in IGNORED_SYSTEM_DIRNAMES


def is_ignored_relative_path(relative_path: str) -> bool:
    parts = relative_path.replace("\\", "/").split("/")
    return any(is_ignored_filesystem_entry(Path(part)) for part in parts if part)


def media_type_for(path: Path) -> str | None:
    if is_ignored_filesystem_entry(path):
        return None
    suffix = path.suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return "image"
    if suffix in VIDEO_EXTENSIONS:
        return "video"
    if suffix in AUDIO_EXTENSIONS:
        return "audio"
    return None


def content_signature_for(path: Path) -> str:
    stat = path.stat()
    return f"{stat.st_size}:{stat.st_mtime_ns}"
