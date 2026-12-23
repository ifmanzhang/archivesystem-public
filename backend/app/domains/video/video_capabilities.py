from __future__ import annotations

import re

from backend.app.domains.video.video_models import FfmpegCapabilities


def parse_ffmpeg_capabilities(
    filters_text: str,
    hwaccels_text: str,
    encoders_text: str,
    libplacebo_help_text: str = "",
) -> FfmpegCapabilities:
    filters = filters_text.lower()
    hwaccels = hwaccels_text.lower()
    encoders = encoders_text.lower()
    libplacebo_help = libplacebo_help_text.lower()
    return FfmpegCapabilities(
        libplacebo="libplacebo" in filters,
        libplacebo_cube_lut=bool(re.search(r"(^|\s)lut\s+<", libplacebo_help, re.MULTILINE)),
        libplacebo_custom_shader="custom_shader_path" in libplacebo_help,
        vulkan=bool(re.search(r"(^|\s)vulkan($|\s)", hwaccels, re.MULTILINE)),
        cuda=bool(re.search(r"(^|\s)cuda($|\s)", hwaccels, re.MULTILINE)),
        scale_cuda="scale_cuda" in filters,
        h264_nvenc="h264_nvenc" in encoders,
        hevc_nvenc="hevc_nvenc" in encoders,
    )
