from __future__ import annotations

import os
from pathlib import Path


def native_video_worker_path() -> Path:
    configured = os.getenv("ARCHIVE_VIDEO_WORKER_PATH")
    if configured:
        return Path(configured).expanduser().resolve()
    return (
        Path(__file__).resolve().parents[4]
        / "native"
        / "video_worker"
        / "build"
        / "Release"
        / "archive-video-worker.exe"
    )


def native_worker_batch_size(width: int, height: int) -> int:
    configured = os.getenv("ARCHIVE_NATIVE_VIDEO_BATCH_SIZE")
    if configured:
        try:
            return max(1, min(16, int(configured)))
        except ValueError:
            pass
    pixels = max(0, width) * max(0, height)
    if pixels >= 3840 * 2160:
        return 2
    if pixels >= 1920 * 1080:
        return 4
    return 8


def native_worker_pipeline_depth(batch_size: int) -> int:
    configured = os.getenv("ARCHIVE_NATIVE_VIDEO_PIPELINE_DEPTH")
    if configured:
        try:
            return max(1, min(4, int(configured)))
        except ValueError:
            pass
    return 2 if batch_size <= 4 else 1


def native_worker_encoder_pool_frames(batch_size: int, pipeline_depth: int) -> int:
    configured = os.getenv("ARCHIVE_NATIVE_VIDEO_ENCODER_POOL_FRAMES")
    if configured:
        try:
            return max(4, min(64, int(configured)))
        except ValueError:
            pass
    return max(4, min(32, int(batch_size) * int(pipeline_depth) + 2))


def ffmpeg_filter_path(path: Path) -> str:
    return str(path).replace("\\", "/").replace(":", "\\:")
