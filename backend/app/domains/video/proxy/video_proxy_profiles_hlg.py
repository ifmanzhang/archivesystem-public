from __future__ import annotations

import os
from pathlib import Path

from backend.app.domains.video.luts.video_lut_models import BUILTIN_HLG_TO_REC709
from backend.app.domains.video.video_models import FfmpegCapabilities, ProxyDiagnostics


def builtin_hlg_proxy_commands(
    *,
    ffmpeg_path: str,
    caps: FfmpegCapabilities,
    source: Path,
    target: Path,
    height: int,
    cpu_fallback: bool,
) -> list[tuple[str, ProxyDiagnostics, list[str]]]:
    allow_cpu_proxy = os.getenv("ARCHIVE_VIDEO_ALLOW_CPU_PROXY", "1").strip().lower() in {"1", "true", "yes", "on"}
    commands: list[tuple[str, ProxyDiagnostics, list[str]]] = []
    # libplacebo/Vulkan is a good GPU HLG path in theory, but on some
    # Windows FFmpeg builds it can crash the child process. Keep the
    # stable zscale+tonemap path as the default and make libplacebo opt-in.
    enable_libplacebo_hlg = os.getenv("ARCHIVE_VIDEO_ENABLE_HLG_LIBPLACEBO", "").strip().lower() in {"1", "true", "yes", "on"}
    if enable_libplacebo_hlg and caps.libplacebo and caps.vulkan and caps.h264_nvenc:
        filter_chain = (
            f"hwupload,libplacebo=w=-2:h={height}:format=yuv420p:"
            "colorspace=bt709:color_primaries=bt709:color_trc=bt709,"
            "hwdownload,format=yuv420p"
        )
        commands.append(
            (
                "builtin_hlg_libplacebo_vulkan_nvenc",
                {
                    "decode": "software_or_hardware",
                    "lut": BUILTIN_HLG_TO_REC709,
                    "scale": "gpu",
                    "encode": "nvenc",
                    "gpu_lut": True,
                    "tone_map": "libplacebo",
                },
                [
                    ffmpeg_path,
                    "-y",
                    "-hide_banner",
                    "-init_hw_device",
                    "vulkan=archive_vk:0",
                    "-filter_hw_device",
                    "archive_vk",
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
    zscale_filter = (
        f"zscale=pin=bt2020:tin=arib-std-b67:min=bt2020nc:t=linear:npl=1000,"
        "format=gbrpf32le,"
        "tonemap=tonemap=hable:desat=0,"
        f"zscale=p=bt709:t=bt709:m=bt709:r=tv,"
        f"scale=-2:{height}:flags=lanczos,format=yuv420p"
    )
    if caps.h264_nvenc and allow_cpu_proxy:
        commands.append(
            (
                "builtin_hlg_zscale_tonemap_nvenc",
                {
                    "decode": "software",
                    "lut": BUILTIN_HLG_TO_REC709,
                    "scale": "cpu",
                    "encode": "nvenc",
                    "gpu_lut": False,
                    "tone_map": "zscale_tonemap",
                },
                [
                    ffmpeg_path,
                    "-y",
                    "-hide_banner",
                    "-i",
                    str(source),
                    "-vf",
                    zscale_filter,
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
                "builtin_hlg_zscale_tonemap_x264",
                {
                    "decode": "software",
                    "lut": BUILTIN_HLG_TO_REC709,
                    "scale": "cpu",
                    "encode": "software",
                    "gpu_lut": False,
                    "tone_map": "zscale_tonemap",
                },
                [
                    ffmpeg_path,
                    "-y",
                    "-hide_banner",
                    "-i",
                    str(source),
                    "-vf",
                    zscale_filter,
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

