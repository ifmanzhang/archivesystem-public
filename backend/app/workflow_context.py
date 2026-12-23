from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from backend.app.core.config import Settings
from backend.app.infrastructure.vector_store import InMemoryVectorStore, QdrantVectorStore
from .domains.video.video_dtos import VideoAssetRow


@dataclass(frozen=True)
class ScanWorkflowContext:
    # Immutable scan dependencies that used to travel as long argument lists.
    root_id: str
    root_path: Path
    sidecar_path: Path
    vector_store: InMemoryVectorStore | QdrantVectorStore
    embedder: Any
    qdrant_collection: str
    vector_dim: int
    exiftool_path: Path | None
    embedding_batch_size: int | None
    thumbnail_workers: int
    raw_full_decode_fallback: bool


@dataclass(frozen=True)
class VideoWorkflowContext:
    # Video processors consume this context instead of depending on ArchiveService.
    settings: Settings
    vector_store: InMemoryVectorStore | QdrantVectorStore
    embedder: Any
    release_embedder: Callable[[], None]
    ensure_no_active_root_jobs: Callable[..., None]
    make_video_runner: Callable[[], Any]
    make_shot_detector: Callable[..., Any]
    asset_source_path: Callable[[Path, VideoAssetRow], Path]
    resolve_video_targets: Callable[..., tuple[str, Any, list[VideoAssetRow]]]
    video_proxy_path: Callable[[str, str], Path] | None = None
    find_temp_video_proxy: Callable[[str], Path | None] | None = None
    delete_temp_video_proxies_for_asset: Callable[[str], int] | None = None
