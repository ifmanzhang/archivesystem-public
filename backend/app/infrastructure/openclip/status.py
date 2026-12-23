from __future__ import annotations

from ...dtos.embedder import EmbedderStatusDto


def compute_status() -> EmbedderStatusDto:
    try:
        import torch
    except Exception as exc:
        return {
            "torch_available": False,
            "error": str(exc),
            "device": "unavailable",
            "cuda_available": False,
        }

    cuda_available = bool(torch.cuda.is_available())
    payload: EmbedderStatusDto = {
        "torch_available": True,
        "torch_version": getattr(torch, "__version__", None),
        "cuda_available": cuda_available,
        "cuda_version": getattr(torch.version, "cuda", None),
        "device_count": int(torch.cuda.device_count()) if cuda_available else 0,
        "device": "cuda" if cuda_available else "cpu",
    }
    if cuda_available:
        payload["device_name"] = torch.cuda.get_device_name(0)
    return payload


