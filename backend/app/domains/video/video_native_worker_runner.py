from __future__ import annotations

import json
import os
import queue
from pathlib import Path
import shutil
import subprocess
import sys
import threading
from typing import Any, Callable

from backend.app.domains.video.video_dtos import VideoStageProgressEvent, video_stage_progress_event
from backend.app.domains.video.video_models import ProxyDiagnostics, VideoMetadata
from backend.app.domains.video.video_proxy_cancel import VideoProxyCancelCheck, VideoProxyCancelled, check_video_proxy_cancelled, terminate_process
from backend.app.domains.video.video_worker_config import (
    native_video_worker_path,
    native_worker_batch_size,
    native_worker_encoder_pool_frames,
    native_worker_pipeline_depth,
)


def render_native_worker_proxy(
    *,
    ffmpeg_path: str,
    source: Path,
    target: Path,
    lut_path: Path,
    metadata: VideoMetadata,
    height: int,
    work_dir: Path | None = None,
    progress_callback: Callable[[VideoStageProgressEvent], None] | None = None,
    cancel_check: VideoProxyCancelCheck = None,
) -> ProxyDiagnostics:
    check_video_proxy_cancelled(cancel_check)
    worker = native_video_worker_path()
    if not worker.exists():
        raise RuntimeError(f"native video worker is not built: {worker}")
    batch_size = native_worker_batch_size(metadata.width or 0, metadata.height or 0)
    pipeline_depth = native_worker_pipeline_depth(batch_size)
    encoder_pool_frames = native_worker_encoder_pool_frames(batch_size, pipeline_depth)
    runner_dir = work_dir or target.parent
    runner_dir.mkdir(parents=True, exist_ok=True)
    job_path = runner_dir / "native_video_worker_job.json"
    request = {
        "source_path": str(source),
        "target_path": str(target),
        "lut_path": str(lut_path),
        "ffmpeg_path": ffmpeg_path,
        "input_width": metadata.width,
        "input_height": metadata.height,
        "pix_fmt": metadata.pix_fmt,
        "fps": metadata.fps or 25.0,
        "output_height": height,
        "codec": "h264_nvenc",
        "batch_size": batch_size,
        "pipeline_depth": pipeline_depth,
        "encoder_pool_frames": encoder_pool_frames,
    }
    job_path.write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
    command = [str(worker), str(job_path)]
    env = native_worker_subprocess_env(ffmpeg_path)
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    assert process.stdout is not None
    assert process.stderr is not None
    last_event: dict[str, Any] = {}
    stdout_queue: queue.Queue[str | None] = queue.Queue()
    stderr_lines: list[str] = []

    def read_stdout() -> None:
        try:
            for stdout_line in process.stdout:
                stdout_queue.put(stdout_line)
        finally:
            stdout_queue.put(None)

    def read_stderr() -> None:
        for stderr_line in process.stderr:
            stderr_lines.append(stderr_line)

    stdout_reader = threading.Thread(target=read_stdout, name="archive-native-video-worker-stdout", daemon=True)
    stderr_reader = threading.Thread(target=read_stderr, name="archive-native-video-worker-stderr", daemon=True)
    stdout_reader.start()
    stderr_reader.start()
    progress_log = runner_dir / "native_video_worker_progress.jsonl"
    with progress_log.open("a", encoding="utf-8") as handle:
        while True:
            try:
                check_video_proxy_cancelled(cancel_check)
                line = stdout_queue.get(timeout=0.25)
            except queue.Empty:
                if process.poll() is not None and not stdout_reader.is_alive():
                    break
                continue
            except VideoProxyCancelled:
                terminate_process(process)
                try:
                    if target.exists():
                        target.unlink()
                except OSError:
                    pass
                raise
            if line is None:
                break
            handle.write(line)
            handle.flush()
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict):
                last_event = event
                if progress_callback is not None:
                    progress_callback(video_stage_progress_event(event))
    return_code = process.wait()
    stdout_reader.join(timeout=1.0)
    stderr_reader.join(timeout=1.0)
    stderr = "".join(stderr_lines)
    if return_code != 0 or last_event.get("event") != "completed":
        error = str(last_event.get("error") or stderr.strip() or f"worker exited with {return_code}")
        raise RuntimeError(error)
    return {
        "profile": "native_cuda_worker",
        "decode": "libavcodec_cpu_mt",
        "lut": "cuda",
        "scale": "cuda",
        "encode": str(last_event.get("encode") or "libavcodec_nvenc"),
        "gpu_lut": True,
        "fps": f"{float(last_event.get('fps_average') or 0.0):.2f}",
        "decode_fps": f"{float(last_event.get('decode_fps') or 0.0):.2f}",
        "cuda_fps": f"{float(last_event.get('cuda_fps') or 0.0):.2f}",
        "encode_fps": f"{float(last_event.get('encode_fps') or 0.0):.2f}",
        "frames": str(last_event.get("frames_done") or ""),
        "output": f"{last_event.get('output_width') or ''}x{last_event.get('output_height') or ''}",
        "output_pix_fmt": str(last_event.get("output_pix_fmt") or "nv12"),
        "output_bit_depth": str(last_event.get("output_bit_depth") or "8"),
        "output_chroma": str(last_event.get("output_chroma") or "4:2:0"),
        "plane_pack": bool(last_event.get("plane_pack") is True),
        "upload_mode": str(last_event.get("upload_mode") or "cudaMemcpy2DAsync_planes"),
        "buffer_pool": bool(last_event.get("buffer_pool") is True),
        "pipeline": str(last_event.get("pipeline") or "p1a_decode_cuda_encode_threads"),
        "zero_copy": bool(last_event.get("zero_copy") is True),
        "download": bool(last_event.get("download") is not False),
        "zero_copy_fallback_reason": str(last_event.get("zero_copy_fallback_reason") or ""),
        "batch_size": str(batch_size),
        "pipeline_depth": str(last_event.get("pipeline_depth") or pipeline_depth),
        "encoder_pool_frames": str(last_event.get("encoder_pool_frames") or encoder_pool_frames),
        "worker_elapsed_ms": str(last_event.get("elapsed_ms") or ""),
        "fallback_errors": "",
    }


def native_worker_subprocess_env(ffmpeg_path: str) -> dict[str, str]:
    env = os.environ.copy()
    path_entries = _native_worker_path_prefixes(ffmpeg_path)
    existing_path = env.get("PATH", "")
    env["PATH"] = os.pathsep.join([*path_entries, existing_path] if existing_path else path_entries)
    return env


def _native_worker_path_prefixes(ffmpeg_path: str) -> list[str]:
    prefixes: list[str] = []
    resolved_ffmpeg = _resolve_ffmpeg_executable(ffmpeg_path)
    if resolved_ffmpeg is not None:
        _append_unique_path(prefixes, resolved_ffmpeg.parent)
    conda_library_bin = Path(sys.prefix) / "Library" / "bin"
    if conda_library_bin.exists():
        _append_unique_path(prefixes, conda_library_bin)
    return prefixes


def _resolve_ffmpeg_executable(ffmpeg_path: str) -> Path | None:
    candidate = Path(ffmpeg_path)
    if candidate.parent != Path(".") or candidate.is_absolute():
        resolved = candidate.expanduser().resolve()
        if resolved.exists():
            return resolved
    located = shutil.which(ffmpeg_path)
    if located:
        return Path(located).resolve()
    return None


def _append_unique_path(output: list[str], path: Path) -> None:
    normalized = str(path.resolve())
    if not any(item.lower() == normalized.lower() for item in output):
        output.append(normalized)
