from __future__ import annotations

import subprocess
from typing import Callable


class VideoProxyCancelled(RuntimeError):
    """Raised when a video proxy render receives a job cancellation request."""


VideoProxyCancelCheck = Callable[[], bool] | None


def check_video_proxy_cancelled(cancel_check: VideoProxyCancelCheck, message: str = "video proxy generation cancelled") -> None:
    if cancel_check is not None and cancel_check():
        raise VideoProxyCancelled(message)


def terminate_process(process, *, timeout_seconds: float = 1.5) -> None:
    if process is None or process.poll() is not None:
        return
    try:
        process.terminate()
    except Exception:
        return
    try:
        process.wait(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        try:
            process.kill()
        except Exception:
            return
        try:
            process.wait(timeout=timeout_seconds)
        except Exception:
            pass


def torch_cuda_memory_snapshot() -> str:
    try:
        import torch

        if not torch.cuda.is_available():
            return ""
        allocated = int(torch.cuda.memory_allocated())
        reserved = int(torch.cuda.memory_reserved())
        return f"allocated={allocated};reserved={reserved}"
    except Exception:
        return ""
