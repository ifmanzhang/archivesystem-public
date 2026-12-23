from __future__ import annotations

import sqlite3
from typing import Callable

from backend.app.domains.jobs.job_manager import JobManager
from backend.app.domains.video.video_dtos import VideoStageProgressEvent, video_stage_progress_event


def make_video_progress_callback(
    conn: sqlite3.Connection,
    *,
    job_id: str,
    stage: str,
    asset_id: str,
    progress_stage: str | None = None,
) -> Callable[[VideoStageProgressEvent], None]:
    def on_progress(event: VideoStageProgressEvent) -> None:
        update_video_progress(
            conn,
            job_id=job_id,
            stage=stage,
            asset_id=asset_id,
            event=event,
            progress_stage=progress_stage,
        )

    return on_progress


def update_video_progress(
    conn: sqlite3.Connection,
    *,
    job_id: str,
    stage: str,
    asset_id: str,
    event: VideoStageProgressEvent,
    progress_stage: str | None = None,
) -> None:
    diagnostic = video_stage_progress_event(event)
    frames_done = int(diagnostic.get("frames_done") or 0)
    total_frames = int(diagnostic.get("total_frames") or diagnostic.get("frames_total") or 0)
    diagnostic["frames_done"] = frames_done
    diagnostic["total_frames"] = total_frames
    if progress_stage:
        diagnostic["stage"] = progress_stage

    JobManager(conn).update_item(
        job_id=job_id,
        stage=stage,
        asset_id=asset_id,
        status="running",
        processed_units=frames_done,
        total_units=total_frames,
        diagnostic=diagnostic,
    )
    JobManager(conn).heartbeat(job_id, scan_phase=progress_stage or stage, progress=diagnostic)
    conn.commit()
