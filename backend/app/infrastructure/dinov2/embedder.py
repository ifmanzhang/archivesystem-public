from __future__ import annotations

from contextlib import nullcontext
import gc
import os
from pathlib import Path
import threading
from typing import Any

from backend.app.infrastructure.openclip.embedder_image_loading import _load_rgb_image


class DinoV2LocalEmbedder:
    """DINOv2 image embedder backed by a local HuggingFace cache."""

    def __init__(
        self,
        *,
        model_id: str,
        dim: int,
        model_name: str,
        cache_dir: Path,
        device: str = "auto",
        offline: bool = True,
        auto_download: bool = True,
        batch_size: int | None = None,
        use_autocast: bool = True,
    ) -> None:
        self.model_id = model_id
        self.dim = dim
        self.model_name = model_name
        self.cache_dir = cache_dir
        self.device_name = device
        self.offline = offline
        self.auto_download = auto_download
        self.batch_size = batch_size
        self.use_autocast = use_autocast
        self._processor: Any | None = None
        self._model: Any | None = None
        self._device: Any | None = None
        self._torch: Any | None = None
        self._runtime_lock = threading.RLock()
        self._model_on_device = False

    def embed_file(self, path: Path, content_signature: str) -> list[float]:
        return self.embed_files_batch([(path, content_signature)])[0][1]

    def embed_files_batch(self, items: list[tuple[Path, str]]) -> list[tuple[Path, list[float]]]:
        if not items:
            return []
        with self._runtime_lock:
            processor, model, torch = self._ensure_loaded()
            self._move_model_to_device()
            output: list[tuple[Path, list[float]]] = []
            for offset in range(0, len(items), self._effective_batch_size()):
                chunk = items[offset : offset + self._effective_batch_size()]
                images = [_load_rgb_image(path) for path, _signature in chunk]
                try:
                    inputs = processor(images=images, return_tensors="pt")
                    if hasattr(inputs, "to"):
                        inputs = inputs.to(self._device)
                    with torch.inference_mode():
                        with self._autocast_context(torch):
                            features = _pooled_features(model(**inputs))
                        features = _normalize_torch(features).float().cpu()
                    for (path, _signature), vector in zip(chunk, features):
                        output.append((path, vector.tolist()))
                finally:
                    for image in images:
                        image.close()
            return output

    def preload(self) -> None:
        with self._runtime_lock:
            self._ensure_loaded()

    def release(self) -> None:
        with self._runtime_lock:
            torch = self._torch
            model = self._model
            device = self._device
            if model is not None and getattr(device, "type", "cpu") == "cuda":
                try:
                    model.to("cpu")
                except Exception:
                    pass
            self._processor = None
            self._model = None
            self._device = None
            self._torch = None
            self._model_on_device = False
            gc.collect()
            if torch is not None and getattr(torch, "cuda", None) is not None:
                try:
                    torch.cuda.empty_cache()
                    torch.cuda.ipc_collect()
                except Exception:
                    pass

    def release_gpu(self) -> None:
        with self._runtime_lock:
            torch = self._torch
            model = self._model
            device = self._device
            if model is not None and getattr(device, "type", "cpu") == "cuda":
                try:
                    model.to("cpu")
                except Exception:
                    pass
            self._model_on_device = False
            if torch is not None and getattr(torch, "cuda", None) is not None:
                try:
                    torch.cuda.empty_cache()
                    torch.cuda.ipc_collect()
                except Exception:
                    pass

    def _ensure_loaded(self):
        if self._model is not None:
            return self._processor, self._model, self._torch

        self.cache_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("HF_HOME", str(self.cache_dir / "huggingface"))
        os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(self.cache_dir / "huggingface" / "hub"))
        os.environ["HF_HUB_OFFLINE"] = "1" if self.offline and not self.auto_download else "0"
        os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
        os.environ.setdefault("OMP_NUM_THREADS", "1")

        try:
            import torch
            from transformers import AutoImageProcessor, AutoModel
        except Exception as exc:
            raise RuntimeError("DINOv2 dependencies are not installed; install transformers and torch before generating DINOv2 vectors.") from exc

        device_name = self.device_name
        if device_name == "auto":
            device_name = "cuda" if torch.cuda.is_available() else "cpu"
        self._device = torch.device(device_name)

        local_only = self.offline and not self.auto_download
        try:
            processor = AutoImageProcessor.from_pretrained(
                self.model_name,
                cache_dir=str(self.cache_dir),
                local_files_only=local_only,
            )
            model = AutoModel.from_pretrained(
                self.model_name,
                cache_dir=str(self.cache_dir),
                local_files_only=local_only,
            )
        except Exception as first_exc:
            if not self.auto_download:
                raise RuntimeError(f"DINOv2 model cache is unavailable for {self.model_name}: {first_exc}") from first_exc
            os.environ["HF_HUB_OFFLINE"] = "0"
            try:
                processor = AutoImageProcessor.from_pretrained(self.model_name, cache_dir=str(self.cache_dir))
                model = AutoModel.from_pretrained(self.model_name, cache_dir=str(self.cache_dir))
            except Exception as download_exc:
                raise RuntimeError(
                    f"DINOv2 automatic model download failed for {self.model_name}; check network access or predownload into {self.cache_dir}. Cause: {download_exc}"
                ) from download_exc

        model.eval()
        self._processor = processor
        self._model = model
        self._torch = torch
        return self._processor, self._model, self._torch

    def _move_model_to_device(self) -> None:
        if self._model_on_device:
            return
        if getattr(self._device, "type", "cpu") == "cuda":
            self._model.to(self._device)
        self._model_on_device = True

    def _effective_batch_size(self) -> int:
        if self.batch_size and self.batch_size > 0:
            return self.batch_size
        return 16 if getattr(self._device, "type", "cpu") == "cuda" else 1

    def _autocast_context(self, torch):
        if not self.use_autocast or getattr(self._device, "type", "cpu") != "cuda":
            return nullcontext()
        return torch.autocast(device_type="cuda", dtype=torch.float16)


def _pooled_features(outputs):
    pooled = getattr(outputs, "pooler_output", None)
    if pooled is not None:
        return pooled
    hidden = getattr(outputs, "last_hidden_state", None)
    if hidden is None:
        raise RuntimeError("DINOv2 model output did not include pooler_output or last_hidden_state")
    return hidden[:, 0]


def _normalize_torch(features):
    return features / features.norm(dim=-1, keepdim=True).clamp_min(1e-12)
