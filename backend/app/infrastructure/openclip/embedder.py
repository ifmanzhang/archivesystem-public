from __future__ import annotations

from typing import TYPE_CHECKING

from .embedder_deterministic import DeterministicLocalEmbedder
from .embedder_openclip import OpenClipLocalEmbedder, _text_prompts
from .status import compute_status
from .embedder_worker import OpenClipWorkerEmbedder

if TYPE_CHECKING:
    from ...core.config import Settings


def create_embedder(settings: Settings):
    if settings.embedding_backend == "deterministic":
        return DeterministicLocalEmbedder(settings.model_id, settings.embedding_dim)
    if settings.embedding_backend == "openclip":
        if settings.openclip_cache_dir is None:
            raise RuntimeError("OpenCLIP 缓存目录未配置。")
        kwargs = dict(
            model_id=settings.model_id,
            dim=settings.embedding_dim,
            model_name=settings.openclip_model_name,
            pretrained=settings.openclip_pretrained,
            cache_dir=settings.openclip_cache_dir,
            device=settings.openclip_device,
            offline=settings.openclip_offline,
            auto_download=settings.openclip_auto_download,
            batch_size=settings.openclip_batch_size,
            preprocess_workers=settings.openclip_preprocess_workers,
            use_autocast=settings.openclip_use_autocast,
            text_gpu_ttl_seconds=settings.openclip_text_gpu_ttl_seconds,
        )
        if settings.openclip_worker_process:
            return OpenClipWorkerEmbedder(**kwargs)
        return OpenClipLocalEmbedder(**kwargs)
    raise RuntimeError(f"未知 embedding 后端：{settings.embedding_backend}")




__all__ = [
    "DeterministicLocalEmbedder",
    "OpenClipLocalEmbedder",
    "OpenClipWorkerEmbedder",
    "compute_status",
    "create_embedder",
    "_text_prompts",
]
