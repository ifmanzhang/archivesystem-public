from __future__ import annotations

import json
from pathlib import Path
import subprocess
from typing import Any

from backend.app.domains.video.video_models import VideoMetadata


def probe_video(ffprobe_path: str, source: Path) -> VideoMetadata:
    command = [
        ffprobe_path,
        "-v",
        "error",
        "-show_streams",
        "-show_format",
        "-print_format",
        "json",
        str(source),
    ]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "ffprobe failed")
    return parse_ffprobe_json(json.loads(result.stdout or "{}"))


def parse_ffprobe_json(payload: dict[str, Any]) -> VideoMetadata:
    video_stream = next((item for item in payload.get("streams", []) if item.get("codec_type") == "video"), {})
    duration = _float_or_none(video_stream.get("duration") or (payload.get("format") or {}).get("duration"))
    fps = _fps(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate"))
    return VideoMetadata(
        codec=_clean(video_stream.get("codec_name") or video_stream.get("codec_long_name")),
        duration=duration,
        fps=fps,
        width=_int_or_none(video_stream.get("width")),
        height=_int_or_none(video_stream.get("height")),
        pix_fmt=_clean(video_stream.get("pix_fmt")),
        color_primaries=_clean(video_stream.get("color_primaries")),
        transfer_characteristics=_clean(video_stream.get("color_transfer")),
        matrix_coefficients=_clean(video_stream.get("color_space")),
        bit_depth=_int_or_none(video_stream.get("bits_per_raw_sample") or video_stream.get("bits_per_sample")),
        profile=_clean(video_stream.get("profile")),
    )


def _fps(value: Any) -> float | None:
    if not value:
        return None
    text = str(value)
    if "/" in text:
        left, right = text.split("/", 1)
        denominator = float(right)
        return float(left) / denominator if denominator else None
    return _float_or_none(text)


def _float_or_none(value: Any) -> float | None:
    try:
        return float(value)
    except Exception:
        return None


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except Exception:
        return None


def _clean(value: Any) -> str | None:
    if value in (None, ""):
        return None
    return str(value)
