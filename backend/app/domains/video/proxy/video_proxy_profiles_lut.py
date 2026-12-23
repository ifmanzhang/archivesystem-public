from __future__ import annotations

import os
from pathlib import Path

from backend.app.domains.video.luts.video_lut_cube import ensure_gpu_lut_shader
from backend.app.domains.video.video_models import FfmpegCapabilities, ProxyDiagnostics
from backend.app.domains.video.video_worker_config import ffmpeg_filter_path


def manual_cube_lut_proxy_commands(
    *,
    ffmpeg_path: str,
    caps: FfmpegCapabilities,
    source: Path,
    target: Path,
    lut_path: Path,
    height: int,
    cpu_fallback: bool,
) -> list[tuple[str, ProxyDiagnostics, list[str]]]:
    lut_filter = ffmpeg_filter_path(lut_path)
    allow_cpu_proxy = os.getenv("ARCHIVE_VIDEO_ALLOW_CPU_PROXY", "0").strip().lower() in {"1", "true", "yes", "on"}
    enable_libplacebo_shader = os.getenv("ARCHIVE_VIDEO_ENABLE_LIBPLACEBO_SHADER", "0").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    commands: list[tuple[str, ProxyDiagnostics, list[str]]] = []
    if enable_libplacebo_shader and caps.libplacebo and caps.libplacebo_custom_shader and caps.vulkan and caps.h264_nvenc:
        shader_path = ensure_gpu_lut_shader(lut_path, target.parent)
        shader_filter = ffmpeg_filter_path(shader_path)
        filter_chain = (
            f"hwupload,libplacebo=w=-2:h={height}:format=yuv420p:"
            f"custom_shader_path='{shader_filter}',hwdownload,format=nv12"
        )
        commands.append(
            (
                "libplacebo_shader_vulkan_nvenc",
                {
                    "decode": "software_or_hardware",
                    "lut": "gpu_shader",
                    "scale": "gpu",
                    "encode": "nvenc",
                    "gpu_lut": True,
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
    if caps.libplacebo and caps.libplacebo_cube_lut and caps.vulkan and caps.h264_nvenc:
        filter_chain = f"hwupload,libplacebo=w=-2:h={height}:format=yuv420p:lut='{lut_filter}',hwdownload,format=yuv420p"
        commands.append(
            (
                "libplacebo_vulkan_nvenc",
                {
                    "decode": "software_or_hardware",
                    "lut": "gpu",
                    "scale": "gpu",
                    "encode": "nvenc",
                    "gpu_lut": True,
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
    if caps.h264_nvenc and caps.scale_cuda and caps.cuda:
        filter_chain = f"scale_cuda=-2:{height}:format=nv12,hwdownload,format=nv12,lut3d=file='{lut_filter}',format=yuv420p"
        command = [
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
            filter_chain,
            "-an",
            "-c:v",
            "h264_nvenc",
            "-preset",
            "p4",
            "-movflags",
            "+faststart",
            str(target),
        ]
        commands.append(
            (
                "cuda_decode_scale_cuda_then_cpu_lut_nvenc",
                {
                    "decode": "hardware",
                    "lut": "cpu",
                    "scale": "gpu",
                    "encode": "nvenc",
                    "gpu_lut": False,
                },
                command,
            )
        )
    if caps.h264_nvenc and caps.scale_cuda:
        filter_chain = f"format=nv12,hwupload_cuda,scale_cuda=-2:{height}:format=nv12,hwdownload,format=nv12,lut3d=file='{lut_filter}',format=yuv420p"
        commands.append(
            (
                "cpu_decode_upload_scale_cuda_then_cpu_lut_nvenc",
                {
                    "decode": "software",
                    "lut": "cpu",
                    "scale": "gpu",
                    "encode": "nvenc",
                    "gpu_lut": False,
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
    if caps.h264_nvenc and allow_cpu_proxy:
        filter_chain = f"scale=-2:{height}:flags=lanczos,lut3d=file='{lut_filter}',format=yuv420p"
        command = [
            ffmpeg_path,
            "-y",
            "-hide_banner",
        ]
        if caps.cuda:
            command.extend(["-hwaccel", "cuda"])
        command.extend(
            [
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
            ]
        )
        commands.append(
            (
                "cpu_scale_then_cpu_lut_nvenc",
                {
                    "decode": "hardware" if caps.cuda else "software",
                    "lut": "cpu",
                    "scale": "cpu",
                    "encode": "nvenc",
                    "gpu_lut": False,
                },
                command,
            )
        )
    if cpu_fallback and allow_cpu_proxy:
        filter_chain = f"scale=-2:{height}:flags=lanczos,lut3d=file='{lut_filter}',format=yuv420p"
        commands.append(
            (
                "cpu_scale_then_cpu_lut_x264",
                {
                    "decode": "software",
                    "lut": "cpu",
                    "scale": "cpu",
                    "encode": "software",
                    "gpu_lut": False,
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

