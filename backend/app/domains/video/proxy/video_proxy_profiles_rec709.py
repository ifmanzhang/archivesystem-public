from __future__ import annotations

import os
from pathlib import Path

from backend.app.domains.video.luts.video_lut_models import DIRECT_REC709_PROXY
from backend.app.domains.video.video_models import FfmpegCapabilities, ProxyDiagnostics


def direct_rec709_proxy_commands(
    *,
    ffmpeg_path: str,
    caps: FfmpegCapabilities,
    source: Path,
    target: Path,
    height: int,
    cpu_fallback: bool,
) -> list[tuple[str, ProxyDiagnostics, list[str]]]:
    allow_cpu_proxy = os.getenv("ARCHIVE_VIDEO_ALLOW_CPU_PROXY", "1").strip().lower() in {"1", "true", "yes", "on"}
    filter_chain = f"scale=-2:{height}:flags=lanczos,format=yuv420p"
    commands: list[tuple[str, ProxyDiagnostics, list[str]]] = []
    if caps.h264_nvenc and caps.cuda and caps.scale_cuda:
        commands.append(
            (
                "direct_rec709_cuda_decode_scale_nvenc",
                {
                    "decode": "hardware",
                    "lut": DIRECT_REC709_PROXY,
                    "scale": "gpu",
                    "encode": "nvenc",
                    "gpu_lut": False,
                    "tone_map": "none",
                },
                [
                    ffmpeg_path,
                    "-y",
                    "-hide_banner",
                    "-hwaccel",
                    "cuda",
                    "-hwaccel_output_format",
                    "cuda",
                    "-i",
                    str(source),
                    "-vf",
                    f"scale_cuda=-2:{height}:format=nv12",
                    "-an",
                    "-c:v",
                    "h264_nvenc",
                    "-preset",
                    "p4",
                    "-movflags",
                    "+faststart",
                    str(target),
                ],
            )
        )
    if caps.h264_nvenc and allow_cpu_proxy:
        commands.append(
            (
                "direct_rec709_scale_nvenc",
                {
                    "decode": "software",
                    "lut": DIRECT_REC709_PROXY,
                    "scale": "cpu",
                    "encode": "nvenc",
                    "gpu_lut": False,
                    "tone_map": "none",
                },
                [
                    ffmpeg_path,
                    "-y",
                    "-hide_banner",
                    "-i",
                    str(source),
                    "-vf",
                    filter_chain,
                    "-an",
                    "-c:v",
                    "h264_nvenc",
                    "-preset",
                    "p4",
                    "-movflags",
                    "+faststart",
                    str(target),
                ],
            )
        )
    if cpu_fallback and allow_cpu_proxy:
        commands.append(
            (
                "direct_rec709_scale_x264",
                {
                    "decode": "software",
                    "lut": DIRECT_REC709_PROXY,
                    "scale": "cpu",
                    "encode": "software",
                    "gpu_lut": False,
                    "tone_map": "none",
                },
                [
                    ffmpeg_path,
                    "-y",
                    "-hide_banner",
                    "-i",
                    str(source),
                    "-vf",
                    filter_chain,
                    "-an",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-movflags",
                    "+faststart",
                    str(target),
                ],
            )
        )
    return commands

