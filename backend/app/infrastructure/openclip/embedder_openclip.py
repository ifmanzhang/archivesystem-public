from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import gc
import os
from pathlib import Path
import threading
from typing import Any

from .embedder_image_loading import _load_and_preprocess


class OpenClipLocalEmbedder:
    """OpenCLIP embedder backed by the local cache, with optional cache-miss download."""

    def __init__(
        self,
        *,
        model_id: str,
        dim: int,
        model_name: str,
        pretrained: str,
        cache_dir: Path,
        device: str = "auto",
        offline: bool = True,
        auto_download: bool = True,
        batch_size: int | None = None,
        preprocess_workers: int = 4,
        use_autocast: bool = True,
        text_gpu_ttl_seconds: float = 30.0,
    ):
        self.model_id = model_id
        self.dim = dim
        self.model_name = model_name
        self.pretrained = pretrained
        self.cache_dir = cache_dir
        self.device_name = device
        self.offline = offline
        self.auto_download = auto_download
        self.batch_size = batch_size
        self.preprocess_workers = max(1, preprocess_workers)
        self.use_autocast = use_autocast
        self.text_gpu_ttl_seconds = max(0.0, float(text_gpu_ttl_seconds))
        self._model: Any | None = None
        self._preprocess: Any | None = None
        self._tokenizer: Any | None = None
        self._device: Any | None = None
        self._torch: Any | None = None
        self._runtime_lock = threading.RLock()
        self._model_on_device = False
        self._text_on_device = False
        self._gpu_release_timer: threading.Timer | None = None

    def embed_file(self, path: Path, content_signature: str) -> list[float]:
        return self.embed_files_batch([(path, content_signature)])[0][1]

    def embed_files_batch(self, items: list[tuple[Path, str]]) -> list[tuple[Path, list[float]]]:
        if not items:
            return []
        with self._runtime_lock:
            self._cancel_gpu_release_timer()
            model, preprocess, _, torch = self._ensure_loaded()
            self._move_full_model_to_device()
            batch_size = self._effective_batch_size()
            output: list[tuple[Path, list[float]]] = []
            for offset in range(0, len(items), batch_size):
                chunk = items[offset : offset + batch_size]
                tensors = torch.stack(self._preprocess_chunk(preprocess, chunk)).to(self._device, non_blocking=True)
                with torch.inference_mode():
                    with self._autocast_context(torch):
                        features = model.encode_image(tensors)
                    features = _normalize_torch(features).float().cpu()
                for (path, _signature), vector in zip(chunk, features):
                    output.append((path, vector.tolist()))
            return output

    def embed_text(self, text: str) -> list[float]:
        with self._runtime_lock:
            model, _, tokenizer, torch = self._ensure_loaded()
            self._move_text_to_device()
            prompts = _text_prompts(text)
            tokens = tokenizer(prompts).to(self._device)
            with torch.inference_mode():
                with self._autocast_context(torch):
                    try:
                        features = model.encode_text(tokens)
                    except RuntimeError as exc:
                        if "device" not in str(exc).lower():
                            raise
                        self._move_full_model_to_device()
                        features = model.encode_text(tokens)
                features = _normalize_torch(features)
                features = _normalize_torch(features.mean(dim=0, keepdim=True))
            vector = features[0].float().cpu().tolist()
            self._schedule_gpu_release(self.text_gpu_ttl_seconds)
            return vector

    def preload(self) -> None:
        with self._runtime_lock:
            self._ensure_loaded()

    def release(self) -> None:
        with self._runtime_lock:
            self._cancel_gpu_release_timer()
            torch = self._torch
            device = self._device
            model = self._model
            if model is not None and getattr(device, "type", "cpu") == "cuda":
                try:
                    model.to("cpu")
                except Exception:
                    pass
            self._model = None
            self._preprocess = None
            self._tokenizer = None
            self._device = None
            self._torch = None
            self._model_on_device = False
            self._text_on_device = False
            gc.collect()
            if torch is not None and getattr(torch, "cuda", None) is not None:
                try:
                    torch.cuda.empty_cache()
                    torch.cuda.ipc_collect()
                except Exception:
                    pass

    def release_gpu(self) -> None:
        with self._runtime_lock:
            self._cancel_gpu_release_timer()
            torch = self._torch
            device = self._device
            model = self._model
            if model is not None and getattr(device, "type", "cpu") == "cuda":
                try:
                    model.to("cpu")
                except Exception:
                    pass
            self._model_on_device = False
            self._text_on_device = False
            if torch is not None and getattr(torch, "cuda", None) is not None:
                try:
                    torch.cuda.empty_cache()
                    torch.cuda.ipc_collect()
                except Exception:
                    pass

    def _ensure_loaded(self):
        if self._model is not None:
            return self._model, self._preprocess, self._tokenizer, self._torch

        self.cache_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("HF_HOME", str(self.cache_dir / "huggingface"))
        os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(self.cache_dir / "huggingface" / "hub"))
        os.environ.setdefault("OPENCLIP_CACHE_DIR", str(self.cache_dir))
        os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
        os.environ.setdefault("OMP_NUM_THREADS", "1")
        self._set_huggingface_offline(self.offline and not self.auto_download)

        try:
            import open_clip
            import torch
        except Exception as exc:
            raise RuntimeError("OpenCLIP 依赖未安装，请先运行 scripts\\windows\\setup.ps1。") from exc

        device_name = self.device_name
        if device_name == "auto":
            device_name = "cuda" if torch.cuda.is_available() else "cpu"
        self._device = torch.device(device_name)

        try:
            model, _, preprocess = self._create_model_and_transforms(open_clip)
        except Exception as exc:
            raise RuntimeError(
                f"OpenCLIP 模型权重不可用，且自动下载失败：{exc}。请检查网络后重试，或运行 "
                "scripts\\windows\\download-openclip.ps1。"
            ) from exc

        model.eval()
        actual_dim = _model_output_dim(model)
        if actual_dim is not None and actual_dim != self.dim:
            raise RuntimeError(
                f"OpenCLIP 输出维度是 {actual_dim}，但当前配置是 {self.dim}。"
                "请同步 ARCHIVE_EMBEDDING_DIM 和 Qdrant collection。"
            )

        self._model = model
        self._preprocess = preprocess
        self._tokenizer = open_clip.get_tokenizer(self.model_name)
        self._torch = torch
        return self._model, self._preprocess, self._tokenizer, self._torch

    def _create_model_and_transforms(self, open_clip):
        try:
            return open_clip.create_model_and_transforms(
                self.model_name,
                pretrained=self.pretrained,
                cache_dir=str(self.cache_dir),
            )
        except Exception:
            if not self.auto_download:
                raise
            self._set_huggingface_offline(False)
            print(
                f"OpenCLIP cache miss for {self.model_name} ({self.pretrained}); downloading into {self.cache_dir}",
                flush=True,
            )
            try:
                result = open_clip.create_model_and_transforms(
                    self.model_name,
                    pretrained=self.pretrained,
                    cache_dir=str(self.cache_dir),
                )
                print("OpenCLIP cache ready.", flush=True)
                return result
            except Exception as download_exc:
                raise RuntimeError(
                    "OpenCLIP automatic model download failed. Check network access, then retry or run "
                    f"scripts\\windows\\download-openclip.ps1. Cause: {download_exc}"
                ) from download_exc

    def _set_huggingface_offline(self, offline: bool) -> None:
        os.environ["HF_HUB_OFFLINE"] = "1" if offline else "0"

    def _move_full_model_to_device(self) -> None:
        if self._model_on_device:
            return
        if getattr(self._device, "type", "cpu") != "cuda":
            self._model_on_device = True
            self._text_on_device = True
            return
        self._model.to(self._device)
        self._model_on_device = True
        self._text_on_device = True

    def _move_text_to_device(self) -> None:
        if self._model_on_device or self._text_on_device:
            return
        if getattr(self._device, "type", "cpu") != "cuda":
            self._text_on_device = True
            return
        model = self._model
        device = self._device
        torch = self._torch
        for name in ("token_embedding", "transformer", "ln_final", "text"):
            module = getattr(model, name, None)
            if module is not None and hasattr(module, "to"):
                try:
                    module.to(device)
                except Exception:
                    pass
        for name in ("positional_embedding", "text_projection", "attn_mask"):
            value = getattr(model, name, None)
            if value is not None and torch is not None and hasattr(value, "to"):
                try:
                    setattr(model, name, value.to(device))
                except Exception:
                    try:
                        value.data = value.data.to(device)
                    except Exception:
                        pass
        self._text_on_device = True

    def _schedule_gpu_release(self, delay_seconds: float) -> None:
        self._cancel_gpu_release_timer()
        if delay_seconds <= 0:
            self.release_gpu()
            return
        timer = threading.Timer(delay_seconds, self.release_gpu)
        timer.daemon = True
        self._gpu_release_timer = timer
        timer.start()

    def _cancel_gpu_release_timer(self) -> None:
        timer = self._gpu_release_timer
        self._gpu_release_timer = None
        if timer is not None:
            timer.cancel()

    def _effective_batch_size(self) -> int:
        if self.batch_size and self.batch_size > 0:
            return self.batch_size
        device_type = getattr(self._device, "type", "cpu")
        return 16 if device_type == "cuda" else 1

    def _preprocess_chunk(self, preprocess, chunk: list[tuple[Path, str]]):
        paths = [path for path, _signature in chunk]
        worker_count = min(self.preprocess_workers, len(paths))
        if worker_count <= 1:
            return [_load_and_preprocess(path, preprocess) for path in paths]
        with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="openclip-preprocess") as executor:
            return list(executor.map(lambda path: _load_and_preprocess(path, preprocess), paths))

    def _autocast_context(self, torch):
        if not self.use_autocast or getattr(self._device, "type", "cpu") != "cuda":
            return nullcontext()
        return torch.autocast(device_type="cuda", dtype=torch.float16)


def _normalize_torch(features):
    return features / features.norm(dim=-1, keepdim=True).clamp_min(1e-12)


def _text_prompts(text: str) -> list[str]:
    query = " ".join(text.strip().split())
    if not query:
        return [""]
    return [
        query,
        f"a photo of {query}",
        f"a clear photo of {query}",
        f"a photograph showing {query}",
        f"an image containing {query}",
    ]


def _model_output_dim(model) -> int | None:
    embed_dim = getattr(model, "embed_dim", None)
    if isinstance(embed_dim, int):
        return embed_dim
    visual_output_dim = getattr(getattr(model, "visual", None), "output_dim", None)
    if isinstance(visual_output_dim, int):
        return visual_output_dim
    text_projection = getattr(model, "text_projection", None)
    shape = getattr(text_projection, "shape", None)
    if shape and len(shape) >= 2:
        return int(shape[-1])
    return None

