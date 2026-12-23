from __future__ import annotations

from typing import Any

from backend.app.infrastructure.sqlite.database import rows_to_dicts
from backend.app.dtos.video import VideoSegmentPayload
from backend.app.core.errors import NotFoundError
from backend.app.domains.video.video_dtos import VideoSegmentLocator, parse_video_segment_locator
from backend.app.domains.video.video_models import (
    VIDEO_INTEREST_SEGMENT,
    VIDEO_KEYFRAME_SEGMENT,
    VIDEO_KEYFRAME_TYPE,
    VIDEO_SHOT_SEGMENT,
)


def video_shots(
    conn,
    *,
    asset_id: str,
    model_id: str,
    qdrant_collection: str,
) -> dict[str, Any]:
    asset = conn.execute("SELECT asset_id, media_type FROM assets WHERE asset_id=?", (asset_id,)).fetchone()
    if not asset or asset["media_type"] != "video":
        raise NotFoundError("video asset not found")
    rows: list[VideoSegmentPayload] = rows_to_dicts(
        conn.execute(
            """
            SELECT s.segment_id, s.segment_type, s.locator_json, s.ordinal, s.status,
                   e.embedding_id, e.status AS embedding_status,
                   d.artifact_id, d.size_bytes AS keyframe_size
            FROM segments s
            LEFT JOIN embeddings e
              ON e.segment_id=s.segment_id
             AND e.model_id=?
             AND e.qdrant_collection=?
             AND e.status='active'
            LEFT JOIN derived_artifacts d
              ON d.segment_id=s.segment_id
             AND d.artifact_type=?
            WHERE s.asset_id=? AND s.segment_type IN (?, ?, ?)
            ORDER BY s.ordinal ASC, s.segment_type ASC
            """,
            (
                model_id,
                qdrant_collection,
                VIDEO_KEYFRAME_TYPE,
                asset_id,
                VIDEO_INTEREST_SEGMENT,
                VIDEO_SHOT_SEGMENT,
                VIDEO_KEYFRAME_SEGMENT,
            ),
        ).fetchall()
    )
    shots: dict[int, dict[str, Any]] = {}
    for row in rows:
        locator: VideoSegmentLocator = parse_video_segment_locator(row["locator_json"])
        index = int(locator.get("segment_index", locator.get("shot_index", row["ordinal"] or 0)) or 0)
        shot = shots.setdefault(
            index,
            {
                "shot_index": index,
                "segment_index": index,
                "segment_type": locator.get("source_segment_type") or row["segment_type"],
                "source": locator.get("source"),
                "start_ms": locator.get("start_ms"),
                "end_ms": locator.get("end_ms"),
                "keyframes": [],
            },
        )
        if row["segment_type"] == VIDEO_KEYFRAME_SEGMENT:
            shot["keyframes"].append(
                {
                    "segment_id": row["segment_id"],
                    "keyframe_ms": locator.get("keyframe_ms"),
                    "embedding_status": "indexed" if row.get("embedding_id") else "missing",
                    "artifact_status": "ready" if row.get("artifact_id") else "missing",
                }
            )
    return {"asset_id": asset_id, "shots": [shots[key] for key in sorted(shots)]}
