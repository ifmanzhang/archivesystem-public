from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import json
import os
import unittest
from unittest import mock

from PIL import Image

from backend.app.infrastructure.exiftool.metadata import normalize_exiftool_record
from backend.app.service import ArchiveService
from backend.app.infrastructure.vector_store import InMemoryVectorStore
from backend.app.domains.video.video import (
    FfmpegCapabilities,
    LutMatch,
    ShotRange,
    VIDEO_INTEREST_SEGMENT,
    VideoMetadata,
    cube_lut_to_mpv_hook,
    detect_video_interest_segments,
    ensure_gpu_lut_shader,
    match_lut,
    parse_ffmpeg_capabilities,
    parse_ffprobe_json,
    read_cube_lut,
    render_video_proxy,
)
from tests.scanner_fixtures import make_settings, temporary_directory


class FakeVideoRunner:
    def probe(self, source: Path) -> VideoMetadata:
        return VideoMetadata(
            codec="h264",
            duration=2.0,
            fps=24.0,
            width=1920,
            height=1080,
            color_primaries="bt709",
            transfer_characteristics="bt709",
            matrix_coefficients="bt709",
            bit_depth=8,
            profile="High",
        )

    def render_proxy(self, source: Path, target: Path, lut: LutMatch, *, height: int, cpu_fallback: bool) -> dict[str, str | bool]:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"fake mp4 proxy")
        return {"profile": "fake_gpu", "decode": "software", "lut": "gpu", "scale": "gpu", "encode": "nvenc", "gpu_lut": True}

    def detect_shots(self, source: Path) -> list[ShotRange]:
        return [ShotRange(0, 0, 1000), ShotRange(1, 1000, 2000)]

    def extract_keyframe(self, source: Path, target: Path, ms: int) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        image = Image.new("RGB", (96, 54), (ms % 255, 80, 120))
        image.save(target, format="JPEG")


class FakeShotDetector:
    name = "fake_transnetv2"

    def detect(self, source: Path, metadata: VideoMetadata) -> list[ShotRange]:
        return [ShotRange(0, 0, 1000), ShotRange(1, 1000, 2000)]


class FakeInterestEmbedder:
    def embed_files_batch(self, items):
        output = []
        for index, (path, _signature) in enumerate(items):
            bucket = index // 120
            output.append((path, [float(bucket), float(index % 17), 1.0, 0.0]))
        return output


class FakeLongVideoRunner(FakeVideoRunner):
    def probe(self, source: Path) -> VideoMetadata:
        return VideoMetadata(codec="h264", duration=803.04, fps=25.0, width=1280, height=720)

    def extract_sample_frames(self, source: Path, target_dir: Path, sample_interval_seconds: float):
        target_dir.mkdir(parents=True, exist_ok=True)
        frames = []
        for index in range(804):
            path = target_dir / f"sample_{index + 1:06d}.jpg"
            path.write_bytes(b"sample")
            frames.append((index * 1000, path))
        return frames


def make_video_settings(base: Path):
    settings = make_settings(base / "app_data")
    lut_dir = base / "video_luts"
    lut_dir.mkdir(parents=True)
    (lut_dir / "rec709.cube").write_text("TITLE rec709\n", encoding="utf-8")
    (lut_dir / "luts.json").write_text(
        json.dumps({"rules": [{"name": "Test Rec709", "match": ["bt709"], "file": "rec709.cube"}]}),
        encoding="utf-8",
    )
    return replace(settings, video_lut_dir=lut_dir)

__all__ = [name for name in globals() if not name.startswith("__")]
