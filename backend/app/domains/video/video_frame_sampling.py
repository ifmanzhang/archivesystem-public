from __future__ import annotations

from pathlib import Path
import subprocess

from backend.app.domains.video.video_models import ShotRange


def extract_sample_frames(ffmpeg_path: str, source: Path, target_dir: Path, sample_interval_seconds: float) -> list[tuple[int, Path]]:
    target_dir.mkdir(parents=True, exist_ok=True)
    for existing in target_dir.glob("sample_*.jpg"):
        existing.unlink()
    interval = max(0.1, float(sample_interval_seconds or 1.0))
    fps_expr = "1" if abs(interval - 1.0) < 0.001 else f"1/{interval:.6f}".rstrip("0").rstrip(".")
    pattern = target_dir / "sample_%06d.jpg"
    command = [
        ffmpeg_path,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(source),
        "-vf",
        f"fps={fps_expr},scale=336:-2",
        "-q:v",
        "3",
        str(pattern),
    ]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "ffmpeg sample frame extraction failed")
    frames = sorted(target_dir.glob("sample_*.jpg"))
    return [(int(index * interval * 1000), path) for index, path in enumerate(frames)]


def detect_content_shots(source: Path, duration_ms: int) -> list[ShotRange]:
    try:
        from scenedetect import ContentDetector, SceneManager, open_video
    except Exception:
        return [ShotRange(0, 0, max(1, duration_ms))]
    video = open_video(str(source))
    scene_manager = SceneManager()
    scene_manager.add_detector(ContentDetector())
    scene_manager.detect_scenes(video=video)
    scene_list = scene_manager.get_scene_list()
    shots: list[ShotRange] = []
    for index, (start, end) in enumerate(scene_list):
        shots.append(ShotRange(index, int(start.get_seconds() * 1000), int(end.get_seconds() * 1000)))
    if not shots:
        shots.append(ShotRange(0, 0, max(1, duration_ms)))
    return shots
