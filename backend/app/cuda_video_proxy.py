from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import queue
import subprocess
import threading
import time
from typing import Any

import numpy as np

from backend.app.domains.video.video_proxy_cancel import VideoProxyCancelCheck, VideoProxyCancelled, check_video_proxy_cancelled, terminate_process

from .gpu_lut import _lut_to_tensor, _read_cube_lut, _sample_lut


@dataclass(frozen=True)
class CudaProxyResult:
    frames: int
    elapsed_seconds: float
    fps: float
    output_width: int
    output_height: int
    batch_size: int


def render_cuda_yuv422p10_proxy(
    *,
    ffmpeg_path: str,
    source: Path,
    target: Path,
    lut_path: Path,
    input_width: int,
    input_height: int,
    output_height: int,
    input_fps: float,
    cancel_check: VideoProxyCancelCheck = None,
) -> CudaProxyResult:
    check_video_proxy_cancelled(cancel_check)
    import torch
    import torch.nn.functional as F

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA proxy renderer requires torch CUDA")
    if input_width <= 0 or input_height <= 0:
        raise RuntimeError("CUDA proxy renderer requires valid video dimensions")
    if input_width % 2 != 0 or input_height % 2 != 0:
        raise RuntimeError("CUDA proxy renderer requires even input dimensions")

    output_width = max(2, int(round(input_width * output_height / input_height / 2) * 2))
    output_height = max(2, int(round(output_height / 2) * 2))
    fps = input_fps if input_fps and input_fps > 0 else 25.0
    batch_size = _cuda_proxy_batch_size(input_width, input_height)

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.stem}.tmp{target.suffix}")
    if tmp.exists():
        tmp.unlink()

    decode_command = [
        ffmpeg_path,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(source),
        "-map",
        "0:v:0",
        "-an",
        "-sn",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "yuv422p10le",
        "pipe:1",
    ]
    encode_command = [
        ffmpeg_path,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "nv12",
        "-s:v",
        f"{output_width}x{output_height}",
        "-r",
        f"{fps:.6f}",
        "-i",
        "pipe:0",
        "-an",
        "-c:v",
        "h264_nvenc",
        "-preset",
        "p4",
        "-movflags",
        "+faststart",
        str(tmp),
    ]

    frame_bytes = input_width * input_height * 4
    lut = _read_cube_lut(lut_path)
    device = "cuda"
    lut_tensor = _lut_to_tensor(torch, lut, device)
    decode = subprocess.Popen(decode_command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    encode = subprocess.Popen(encode_command, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert decode.stdout is not None
    assert encode.stdin is not None

    frames = 0
    started_at = time.perf_counter()
    frame_queue: queue.Queue[list[bytes] | BaseException | None] = queue.Queue(maxsize=3)

    def read_decode_batches() -> None:
        try:
            while True:
                batch = _read_frame_batch(decode.stdout, frame_bytes, batch_size)
                if not batch:
                    break
                frame_queue.put(batch)
        except BaseException as exc:  # noqa: BLE001 - cross-thread propagation.
            frame_queue.put(exc)
        finally:
            frame_queue.put(None)

    reader = threading.Thread(target=read_decode_batches, name="archive-cuda-proxy-reader", daemon=True)
    reader.start()
    try:
        while True:
            check_video_proxy_cancelled(cancel_check)
            try:
                item = frame_queue.get(timeout=0.25)
            except queue.Empty:
                if decode.poll() is not None and not reader.is_alive():
                    break
                continue
            if item is None:
                break
            if isinstance(item, BaseException):
                raise item
            batch = item
            with torch.inference_mode():
                nv12_batch = _process_yuv422p10_frames_to_nv12_batch(
                    torch,
                    F,
                    batch,
                    width=input_width,
                    height=input_height,
                    output_width=output_width,
                    output_height=output_height,
                    lut_tensor=lut_tensor,
                    lut=lut,
                )
            encode.stdin.write(nv12_batch)
            frames += len(batch)
    except VideoProxyCancelled:
        terminate_process(decode)
        terminate_process(encode)
        if tmp.exists():
            tmp.unlink()
        raise
    finally:
        try:
            encode.stdin.close()
        except OSError:
            pass
        reader.join(timeout=2.0)
        try:
            torch.cuda.empty_cache()
        except Exception:
            pass
    decode_stderr = (decode.stderr.read() if decode.stderr else b"").decode("utf-8", errors="replace")
    encode_stderr = (encode.stderr.read() if encode.stderr else b"").decode("utf-8", errors="replace")
    decode_code = decode.wait()
    encode_code = encode.wait()
    torch.cuda.synchronize()
    elapsed = max(0.001, time.perf_counter() - started_at)
    if decode_code != 0:
        if tmp.exists():
            tmp.unlink()
        raise RuntimeError(f"CUDA proxy decode failed: {decode_stderr.strip() or decode_code}")
    if encode_code != 0:
        if tmp.exists():
            tmp.unlink()
        raise RuntimeError(f"CUDA proxy encode failed: {encode_stderr.strip() or encode_code}")
    if frames == 0:
        if tmp.exists():
            tmp.unlink()
        raise RuntimeError("CUDA proxy renderer produced no frames")
    os.replace(tmp, target)
    return CudaProxyResult(
        frames=frames,
        elapsed_seconds=elapsed,
        fps=frames / elapsed,
        output_width=output_width,
        output_height=output_height,
        batch_size=batch_size,
    )


def _cuda_proxy_batch_size(width: int, height: int) -> int:
    configured = os.getenv("ARCHIVE_CUDA_PROXY_BATCH_SIZE")
    if configured:
        try:
            return max(1, min(16, int(configured)))
        except ValueError:
            pass
    pixels = width * height
    if pixels >= 3840 * 2160:
        return 2
    if pixels >= 1920 * 1080:
        return 4
    return 8


def _read_frame_batch(stream: Any, frame_bytes: int, batch_size: int) -> list[bytes]:
    frames: list[bytes] = []
    for _index in range(batch_size):
        frame = stream.read(frame_bytes)
        if not frame:
            break
        if len(frame) != frame_bytes:
            raise RuntimeError(f"Incomplete raw frame from ffmpeg: {len(frame)} of {frame_bytes} bytes")
        frames.append(frame)
    return frames


def _process_yuv422p10_frames_to_nv12_batch(
    torch: Any,
    F: Any,
    frames: list[bytes],
    *,
    width: int,
    height: int,
    output_width: int,
    output_height: int,
    lut_tensor: Any,
    lut: dict[str, Any],
) -> bytes:
    batch = len(frames)
    samples = np.frombuffer(b"".join(frames), dtype="<u2").reshape(batch, -1)
    y_count = width * height
    uv_count = (width // 2) * height
    y = samples[:, :y_count].reshape(batch, height, width)
    u = samples[:, y_count : y_count + uv_count].reshape(batch, height, width // 2)
    v = samples[:, y_count + uv_count : y_count + uv_count * 2].reshape(batch, height, width // 2)

    y_t = torch.from_numpy(y.astype(np.float32, copy=True)).pin_memory().to("cuda", non_blocking=True) / 1023.0
    u_t = torch.from_numpy(u.astype(np.float32, copy=True)).pin_memory().to("cuda", non_blocking=True) / 1023.0
    v_t = torch.from_numpy(v.astype(np.float32, copy=True)).pin_memory().to("cuda", non_blocking=True) / 1023.0
    u_full = torch.repeat_interleave(u_t, 2, dim=2) - 0.5
    v_full = torch.repeat_interleave(v_t, 2, dim=2) - 0.5

    # BT.709 full-range YUV to RGB. The LUT is expected to map camera/log RGB to Rec.709 display RGB.
    r = y_t + 1.5748 * v_full
    g = y_t - 0.1873 * u_full - 0.4681 * v_full
    b = y_t + 1.8556 * u_full
    rgb = torch.stack((r, g, b), dim=-1).clamp_(0.0, 1.0)
    rgb = _sample_lut(torch, rgb, lut_tensor, lut).clamp(0.0, 1.0)

    nchw = rgb.permute(0, 3, 1, 2).contiguous()
    resized = F.interpolate(nchw, size=(output_height, output_width), mode="bilinear", align_corners=False)
    r2, g2, b2 = resized[:, 0], resized[:, 1], resized[:, 2]

    y_out = (0.2126 * r2 + 0.7152 * g2 + 0.0722 * b2).clamp(0.0, 1.0)
    u_out = ((b2 - y_out) / 1.8556 + 0.5).clamp(0.0, 1.0)
    v_out = ((r2 - y_out) / 1.5748 + 0.5).clamp(0.0, 1.0)
    uv = torch.stack((u_out, v_out), dim=1)
    uv_420 = F.avg_pool2d(uv, kernel_size=2, stride=2)
    u_420, v_420 = uv_420[:, 0], uv_420[:, 1]

    y_u8 = (y_out.mul(255.0).round().to(torch.uint8).contiguous().cpu().numpy())
    uv_interleaved = torch.stack((u_420, v_420), dim=-1)
    uv_u8 = (uv_interleaved.mul(255.0).round().to(torch.uint8).contiguous().cpu().numpy())
    # NV12 按帧排列：每帧先 Y 平面，再交错的 UV 平面。若整批先拼 Y 再拼 UV，批大小 > 1 时编码器会读错色度，出现品红 / 绿色块。
    return b"".join(y_u8[index].tobytes() + uv_u8[index].tobytes() for index in range(batch))
