from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ScanStats:
    total_files: int = 0
    processed_files: int = 0
    created_assets: int = 0
    updated_assets: int = 0
    skipped_files: int = 0
    failed_files: int = 0


@dataclass
class FileIndexResult:
    status: str
    embedding_task: "EmbeddingTask | None" = None
    thumbnail_task: "ThumbnailTask | None" = None
    embedding_tasks: list["EmbeddingTask"] = field(default_factory=list)


@dataclass
class EmbeddingTask:
    asset_id: str
    segment_id: str
    embedding_id: str
    old_embedding_id: str | None
    file_path: Path
    content_signature: str
    vector_dim: int
    model_id: str | None = None
    qdrant_collection: str | None = None


@dataclass
class ThumbnailTask:
    asset_id: str
    file_path: Path


@dataclass
class ThumbnailResult:
    task: ThumbnailTask
    thumbnail: bytes | None
    error: str | None = None
    generation_method: str | None = None
