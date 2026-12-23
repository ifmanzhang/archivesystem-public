from __future__ import annotations

from pathlib import Path
import subprocess

from backend.app.domains.video.video_capabilities import parse_ffmpeg_capabilities
from backend.app.domains.video.video_models import FfmpegCapabilities


def ffmpeg_text(ffmpeg_path: str, flag: str) -> str:
    result = subprocess.run(
        [ffmpeg_path, "-hide_banner", flag],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return (result.stdout or "") + "\n" + (result.stderr or "")


def ffmpeg_filter_help(ffmpeg_path: str, filter_name: str) -> str:
    result = subprocess.run(
        [ffmpeg_path, "-hide_banner", "-h", f"filter={filter_name}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return (result.stdout or "") + "\n" + (result.stderr or "")


def load_ffmpeg_capabilities(ffmpeg_path: str) -> FfmpegCapabilities:
    filters = ffmpeg_text(ffmpeg_path, "-filters")
    hwaccels = ffmpeg_text(ffmpeg_path, "-hwaccels")
    encoders = ffmpeg_text(ffmpeg_path, "-encoders")
    libplacebo_help = ffmpeg_filter_help(ffmpeg_path, "libplacebo")
    return parse_ffmpeg_capabilities(filters, hwaccels, encoders, libplacebo_help)


def write_proxy_attempt_log(
    directory: Path,
    *,
    profile: str,
    command: list[str],
    source: Path,
    target: Path,
    status: str,
    detail: str,
) -> None:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        source_text = str(source)
        target_text = str(target)
        safe_command = [
            "<source>" if part == source_text else "<target>" if part == target_text else part
            for part in command
        ]
        safe_detail = detail.replace(source_text, "<source>").replace(target_text, "<target>")
        log_path = directory / "ffmpeg_proxy_attempts.log"
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(f"profile={profile}\n")
            handle.write(f"status={status}\n")
            handle.write("command=" + " ".join(safe_command) + "\n")
            if safe_detail:
                handle.write("detail=" + safe_detail.replace("\r", "").strip() + "\n")
            handle.write("\n")
    except OSError:
        pass
