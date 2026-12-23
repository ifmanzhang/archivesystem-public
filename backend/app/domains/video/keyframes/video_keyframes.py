from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image

from backend.app.core.ids import embedding_id_for, segment_id_for
from backend.app.core.security import safe_video_keyframe_relative_path
from backend.app.domains.video.video_dtos import VideoAssetRow, VideoKeyframeArtifact, VideoKeyframeRecord, parse_video_segment_locator, video_keyframe_artifact, video_segment_locator
from backend.app.domains.video.luts.video_luts import LutMatch, is_builtin_hlg_to_rec709 as _is_builtin_hlg_to_rec709
from backend.app.domains.video.video_models import VIDEO_INTEREST_SEGMENT, VIDEO_KEYFRAME_SEGMENT, VIDEO_KEYFRAME_TYPE, ShotRange, VideoRunner
from backend.app.domains.video.segments.video_segments import upsert_segment



def extract_video_keyframes(
    conn,
    *,
    asset: VideoAssetRow,
    source_path: Path,
    derived_dir: Path,
    runner: VideoRunner,
    shots: list[ShotRange],
    lut: LutMatch | None = None,
    force: bool = False,
) -> list[VideoKeyframeRecord]:
    if not shots:
        raise RuntimeError("No video interest segments available for keyframe extraction")
    keyframes: list[VideoKeyframeRecord] = []
    for shot in shots:
        parent_locator = video_segment_locator(shot.locator or {"shot_index": shot.shot_index, "start_ms": shot.start_ms, "end_ms": shot.end_ms})
        parent_segment_type = str(parent_locator.get("segment_type") or VIDEO_INTEREST_SEGMENT)
        parent_locator.pop("segment_type", None)
        ordinal = int(parent_locator.get("segment_index", parent_locator.get("shot_index", shot.shot_index)) or shot.shot_index)
        parent_segment_id = segment_id_for(asset["asset_id"], parent_segment_type, parent_locator)
        upsert_segment(conn, parent_segment_id, asset["asset_id"], parent_segment_type, parent_locator, ordinal)
        keyframe_locator = video_segment_locator({
            **parent_locator,
            "source_segment_id": parent_segment_id,
            "source_segment_type": parent_segment_type,
            "keyframe_ms": shot.keyframe_ms,
            "keyframe_index": 0,
        })
        keyframe_segment_id = segment_id_for(asset["asset_id"], VIDEO_KEYFRAME_SEGMENT, keyframe_locator)
        upsert_segment(conn, keyframe_segment_id, asset["asset_id"], VIDEO_KEYFRAME_SEGMENT, keyframe_locator, ordinal)
        keyframe_relative = safe_video_keyframe_relative_path(asset["asset_id"], ordinal)
        keyframe_path = derived_dir / keyframe_relative
        existing_artifact = conn.execute(
            """
            SELECT segment_id
            FROM derived_artifacts
            WHERE asset_id=? AND artifact_type=? AND COALESCE(artifact_path, relative_path)=?
            """,
            (asset["asset_id"], VIDEO_KEYFRAME_TYPE, keyframe_relative),
        ).fetchone()
        if existing_artifact and existing_artifact.get("segment_id") != keyframe_segment_id and keyframe_path.exists():
            keyframe_path.unlink()
        if force and keyframe_path.exists():
            keyframe_path.unlink()
        if not keyframe_path.exists():
            method = getattr(runner, "extract_keyframe_lut", None)
            if lut is not None and (lut.lut_path or _is_builtin_hlg_to_rec709(lut)) and callable(method):
                diagnostics = method(source_path, keyframe_path, shot.keyframe_ms, lut)
                artifact_source = str(diagnostics.get("profile") or "ffmpeg_keyframe_lut")
            else:
                runner.extract_keyframe(source_path, keyframe_path, shot.keyframe_ms)
                artifact_source = "ffmpeg_keyframe"
        else:
            artifact_source = "existing_keyframe"
        _ensure_jpeg(keyframe_path)
        artifact: VideoKeyframeArtifact = video_keyframe_artifact(
            asset_id=asset["asset_id"],
            segment_id=keyframe_segment_id,
            artifact_path=keyframe_relative,
            keyframe_ms=shot.keyframe_ms,
            size_bytes=keyframe_path.stat().st_size,
            generation_method=artifact_source,
        )
        _write_artifact(
            conn,
            artifact["asset_id"],
            artifact["segment_id"],
            VIDEO_KEYFRAME_TYPE,
            artifact["artifact_path"],
            artifact["size_bytes"],
            artifact["generation_method"],
        )
        keyframes.append(
            {
                "embedding_id": embedding_id_for(
                    keyframe_segment_id,
                    "",
                    "",
                    f"{asset['content_signature']}:{shot.keyframe_ms}",
                ),
                "path": keyframe_path,
                "segment_id": keyframe_segment_id,
                "asset_id": asset["asset_id"],
                "signature": f"{asset['content_signature']}:{shot.keyframe_ms}",
                "locator": keyframe_locator,
            }
        )
    return keyframes


def load_video_keyframes(conn, *, asset: VideoAssetRow, derived_dir: Path) -> list[VideoKeyframeRecord]:
    rows = conn.execute(
        """
        SELECT d.segment_id, COALESCE(d.artifact_path, d.relative_path) AS artifact_path, s.locator_json
        FROM derived_artifacts d
        JOIN segments s ON s.segment_id=d.segment_id
        WHERE d.asset_id=? AND d.artifact_type=? AND s.segment_type=? AND s.status='active'
        ORDER BY s.ordinal ASC
        """,
        (asset["asset_id"], VIDEO_KEYFRAME_TYPE, VIDEO_KEYFRAME_SEGMENT),
    ).fetchall()
    keyframes: list[VideoKeyframeRecord] = []
    for row in rows:
        locator = parse_video_segment_locator(row["locator_json"])
        keyframe_ms = int(locator.get("keyframe_ms", 0) or 0)
        keyframes.append(
            {
                "path": derived_dir / row["artifact_path"],
                "segment_id": row["segment_id"],
                "asset_id": asset["asset_id"],
                "signature": f"{asset['content_signature']}:{keyframe_ms}",
                "locator": locator,
            }
        )
    return keyframes


def _write_artifact(
    conn,
    asset_id: str,
    segment_id: str | None,
    artifact_type: str,
    relative_path: str,
    size_bytes: int,
    generation_method: str,
) -> None:
    artifact_id = f"{asset_id}:{segment_id or 'asset'}:{artifact_type}"
    conn.execute(
        """
        INSERT INTO derived_artifacts(
          artifact_id, asset_id, segment_id, artifact_type, relative_path, artifact_path,
          generation_method, source_content_signature, cache_version, export_policy,
          rebuildable, error_message, encrypted, size_bytes
        )
        VALUES (
          ?, ?, ?, ?, ?, ?, ?,
          (SELECT content_signature FROM assets WHERE asset_id=?),
          ?, 'rebuildable', 1, NULL, 0, ?
        )
        ON CONFLICT(artifact_id) DO UPDATE SET
          segment_id=excluded.segment_id,
          relative_path=excluded.relative_path,
          artifact_path=excluded.artifact_path,
          generation_method=excluded.generation_method,
          source_content_signature=excluded.source_content_signature,
          cache_version=excluded.cache_version,
          export_policy=excluded.export_policy,
          rebuildable=excluded.rebuildable,
          error_message=NULL,
          encrypted=0,
          size_bytes=excluded.size_bytes,
          updated_at=CURRENT_TIMESTAMP
        """,
        (
            artifact_id,
            asset_id,
            segment_id,
            artifact_type,
            relative_path,
            relative_path,
            generation_method,
            asset_id,
            generation_method or artifact_type,
            size_bytes,
        ),
    )


def _ensure_jpeg(path: Path) -> None:
    with Image.open(path) as image:
        image.verify()





