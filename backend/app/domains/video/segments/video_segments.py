from __future__ import annotations

from backend.app.domains.video.video_dtos import VideoSegmentLocator, serialize_video_segment_locator


def upsert_segment(conn, segment_id: str, asset_id: str, segment_type: str, locator: VideoSegmentLocator, ordinal: int) -> None:
    conn.execute(
        """
        INSERT INTO segments(segment_id, asset_id, segment_type, locator_json, ordinal, status)
        VALUES (?, ?, ?, ?, ?, 'active')
        ON CONFLICT(asset_id, segment_type, locator_json) DO UPDATE SET status='active'
        """,
        (segment_id, asset_id, segment_type, serialize_video_segment_locator(locator), ordinal),
    )
