from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.app.core.ids import segment_id_for
from backend.app.domains.video.video_dtos import VideoAssetRow
from backend.app.domains.video.video_models import VIDEO_INTEREST_SEGMENT, VIDEO_KEYFRAME_SEGMENT, VIDEO_SHOT_SEGMENT, ShotDetector, ShotRange, VideoMetadata, VideoRunner
from backend.app.domains.video.segments.video_segments import upsert_segment



def detect_video_shots(
    conn,
    *,
    asset: VideoAssetRow,
    source_path: Path,
    metadata: VideoMetadata,
    runner: VideoRunner,
    shot_detector: ShotDetector | None = None,
) -> list[ShotRange]:
    if shot_detector is not None:
        shots = shot_detector.detect(source_path, metadata)
    elif hasattr(runner, "detect_shots"):
        shots = getattr(runner, "detect_shots")(source_path)
    else:
        raise RuntimeError("No video shot detector is configured")
    normalized_shots: list[ShotRange] = []
    for shot in shots:
        shot_locator = {"shot_index": shot.shot_index, "start_ms": shot.start_ms, "end_ms": shot.end_ms}
        shot_segment_id = segment_id_for(asset["asset_id"], VIDEO_SHOT_SEGMENT, shot_locator)
        upsert_segment(conn, shot_segment_id, asset["asset_id"], VIDEO_SHOT_SEGMENT, shot_locator, shot.shot_index)
        normalized_shots.append(ShotRange(shot.shot_index, shot.start_ms, shot.end_ms, {"segment_type": VIDEO_SHOT_SEGMENT, **shot_locator}))
    return normalized_shots


def load_video_shots(conn, asset_id: str) -> list[ShotRange]:
    rows = conn.execute(
        """
        SELECT locator_json
        FROM segments
        WHERE asset_id=? AND segment_type=? AND status='active'
        ORDER BY ordinal ASC
        """,
        (asset_id, VIDEO_SHOT_SEGMENT),
    ).fetchall()
    shots: list[ShotRange] = []
    for index, row in enumerate(rows):
        try:
            locator = json.loads(row["locator_json"] or "{}")
            shots.append(
                ShotRange(
                    int(locator.get("shot_index", index)),
                    int(locator.get("start_ms", 0)),
                    int(locator.get("end_ms", 0)),
                )
            )
        except Exception:
            continue
    return shots


def load_video_segments(conn, asset_id: str) -> list[ShotRange]:
    rows = conn.execute(
        """
        SELECT segment_type, locator_json
        FROM segments
        WHERE asset_id=? AND segment_type IN (?, ?) AND status='active'
        ORDER BY CASE WHEN segment_type=? THEN 0 ELSE 1 END, ordinal ASC
        """,
        (asset_id, VIDEO_INTEREST_SEGMENT, VIDEO_SHOT_SEGMENT, VIDEO_INTEREST_SEGMENT),
    ).fetchall()
    interest_rows = [row for row in rows if row["segment_type"] == VIDEO_INTEREST_SEGMENT]
    selected_rows = interest_rows or [row for row in rows if row["segment_type"] == VIDEO_SHOT_SEGMENT]
    segments: list[ShotRange] = []
    for index, row in enumerate(selected_rows):
        try:
            locator = json.loads(row["locator_json"] or "{}")
        except Exception:
            locator = {}
        start_ms = int(locator.get("start_ms", 0) or 0)
        end_ms = int(locator.get("end_ms", 0) or 0)
        segment_index = int(locator.get("segment_index", locator.get("shot_index", index)) or index)
        locator.setdefault("segment_type", row["segment_type"])
        segments.append(ShotRange(segment_index, start_ms, end_ms, locator))
    return segments


