from __future__ import annotations

from backend.app.core.config import Settings
from backend.app.domains.video.video import LocalVideoRunner
from backend.app.domains.video.segments.video_shot_detectors import make_shot_detector


def make_video_runner(settings: Settings) -> LocalVideoRunner:
    return LocalVideoRunner(
        ffmpeg_path=settings.ffmpeg_path,
        ffprobe_path=settings.ffprobe_path,
        work_dir=settings.temp_dir / "video_proxy_work",
        attempt_log_dir=settings.logs_dir / "video_proxy_attempts",
    )


def make_workflow_shot_detector(
    settings: Settings,
    *,
    detector_name: str | None = None,
    cut_threshold: float | None = None,
    gradual_threshold: float | None = None,
    min_shot_frames: int | None = None,
    merge_gap_frames: int | None = None,
):
    return make_shot_detector(
        settings,
        detector_name=detector_name,
        cut_threshold=cut_threshold,
        gradual_threshold=gradual_threshold,
        min_shot_frames=min_shot_frames,
        merge_gap_frames=merge_gap_frames,
    )
