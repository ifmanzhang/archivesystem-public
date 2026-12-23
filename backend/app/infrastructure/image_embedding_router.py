from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.app.core.config import Settings
from backend.app.infrastructure.dinov2 import DinoV2LocalEmbedder


@dataclass(frozen=True)
class ImageEmbeddingTarget:
    embedder: Any
    model_id: str
    qdrant_collection: str
    vector_dim: int


class ImageEmbeddingRouter:
    """Routes image embedding work across the primary model and optional secondary models."""

    def __init__(self, primary_embedder: Any, targets: list[ImageEmbeddingTarget]) -> None:
        self.primary_embedder = primary_embedder
        self._targets = targets
        self.model_id = getattr(primary_embedder, "model_id", targets[0].model_id if targets else None)
        self.dim = getattr(primary_embedder, "dim", targets[0].vector_dim if targets else None)
        self.batch_size = getattr(primary_embedder, "batch_size", None)

    def embed_file(self, path, content_signature: str):
        return self.primary_embedder.embed_file(path, content_signature)

    def embed_files_batch(self, items):
        return self.primary_embedder.embed_files_batch(items)

    def embed_text(self, text: str):
        return self.primary_embedder.embed_text(text)

    def preload(self) -> None:
        for target in self._targets:
            preload = getattr(target.embedder, "preload", None)
            if callable(preload):
                preload()

    def release(self) -> None:
        seen: set[int] = set()
        for target in self._targets:
            identity = id(target.embedder)
            if identity in seen:
                continue
            seen.add(identity)
            release = getattr(target.embedder, "release", None)
            if callable(release):
                release()

    def release_gpu(self) -> None:
        seen: set[int] = set()
        for target in self._targets:
            identity = id(target.embedder)
            if identity in seen:
                continue
            seen.add(identity)
            release_gpu = getattr(target.embedder, "release_gpu", None)
            if callable(release_gpu):
                release_gpu()

    def image_embedding_targets(self, *, default_collection: str, default_dim: int) -> list[ImageEmbeddingTarget]:
        del default_collection, default_dim
        return list(self._targets)

    def image_embedding_embedder(self, model_id: str, qdrant_collection: str):
        for target in self._targets:
            if target.model_id == model_id and target.qdrant_collection == qdrant_collection:
                return target.embedder
        raise KeyError(f"Unknown image embedding target: {model_id} / {qdrant_collection}")


def create_image_embedding_router(settings: Settings, primary_embedder: Any):
    if callable(getattr(primary_embedder, "image_embedding_targets", None)):
        return primary_embedder

    primary_model_id = getattr(primary_embedder, "model_id", settings.model_id)
    primary_vector_dim = getattr(primary_embedder, "dim", settings.embedding_dim)
    targets = [
        ImageEmbeddingTarget(
            embedder=primary_embedder,
            model_id=primary_model_id,
            qdrant_collection=settings.qdrant_collection,
            vector_dim=primary_vector_dim,
        )
    ]
    if settings.dinov2_enabled:
        if settings.dinov2_cache_dir is None:
            raise RuntimeError("DINOv2 cache directory is not configured")
        dinov2 = DinoV2LocalEmbedder(
            model_id=settings.dinov2_model_id,
            dim=settings.dinov2_embedding_dim,
            model_name=settings.dinov2_model_name,
            cache_dir=settings.dinov2_cache_dir,
            device=settings.dinov2_device,
            offline=settings.dinov2_offline,
            auto_download=settings.dinov2_auto_download,
            batch_size=settings.dinov2_batch_size,
            use_autocast=settings.dinov2_use_autocast,
        )
        targets.append(
            ImageEmbeddingTarget(
                embedder=dinov2,
                model_id=settings.dinov2_model_id,
                qdrant_collection=settings.dinov2_qdrant_collection,
                vector_dim=settings.dinov2_embedding_dim,
            )
        )
    if len(targets) == 1:
        return primary_embedder
    return ImageEmbeddingRouter(primary_embedder, targets)


__all__ = ["ImageEmbeddingRouter", "ImageEmbeddingTarget", "create_image_embedding_router"]
