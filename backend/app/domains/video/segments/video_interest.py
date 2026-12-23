from __future__ import annotations

from pathlib import Path

from backend.app.core.ids import segment_id_for
from backend.app.domains.video.video_dtos import VideoAssetRow
from backend.app.domains.video.video_models import VIDEO_INTEREST_SEGMENT, VIDEO_KEYFRAME_SEGMENT, ShotRange, VideoMetadata, VideoRunner
from backend.app.domains.video.segments.video_segments import upsert_segment


def detect_video_interest_segments(
    conn,
    *,
    asset: VideoAssetRow,
    source_path: Path,
    metadata: VideoMetadata,
    runner: VideoRunner,
    embedder,
    temp_dir: Path,
    sample_interval_seconds: float = 1.0,
    min_segment_seconds: float = 30.0,
    target_segment_seconds: float = 60.0,
    max_segment_seconds: float = 90.0,
    keyframes_per_segment: int = 1,
) -> list[ShotRange]:
    duration_ms = max(1, int(float(metadata.duration or 0) * 1000))
    if duration_ms <= 1:
        duration_ms = max(1, int((metadata.fps or 25.0) * 1000))
    sample_interval_seconds = max(0.25, float(sample_interval_seconds or 1.0))
    min_segment_ms = max(1000, int(float(min_segment_seconds or 30.0) * 1000))
    target_segment_ms = max(min_segment_ms, int(float(target_segment_seconds or 60.0) * 1000))
    max_segment_ms = max(target_segment_ms, int(float(max_segment_seconds or 90.0) * 1000))
    keyframes_per_segment = max(1, int(keyframes_per_segment or 1))

    sample_dir = temp_dir / "samples" / asset["asset_id"]
    frames = _extract_interest_sample_frames(runner, source_path, sample_dir, sample_interval_seconds, duration_ms)
    boundaries: list[int] = []
    diagnostic_source = "uniform"
    if len(frames) >= 3 and duration_ms > max_segment_ms:
        try:
            vectors = embedder.embed_files_batch([(path, f"{asset['content_signature']}:interest:{ms}") for ms, path in frames])
            features = _normalized_feature_matrix([vector for _path, vector in vectors])
            boundaries = _interest_boundaries_from_features(features, frames, duration_ms, target_segment_ms)
            if boundaries:
                diagnostic_source = "openclip_kts"
        except Exception:
            boundaries = []
            diagnostic_source = "uniform"
    ranges = _ranges_from_boundaries(boundaries, duration_ms)
    ranges = _postprocess_interest_ranges(ranges, duration_ms, min_segment_ms, target_segment_ms, max_segment_ms)
    if len(ranges) <= 1 and duration_ms > max_segment_ms:
        ranges = _uniform_ranges(duration_ms, target_segment_ms)
        diagnostic_source = "uniform"

    conn.execute(
        "UPDATE segments SET status='superseded' WHERE asset_id=? AND segment_type IN (?, ?)",
        (asset["asset_id"], VIDEO_INTEREST_SEGMENT, VIDEO_KEYFRAME_SEGMENT),
    )
    segments: list[ShotRange] = []
    for index, (start_ms, end_ms) in enumerate(ranges):
        keyframe_ms = max(start_ms, int((start_ms + end_ms) / 2))
        locator = {
            "segment_index": index,
            "source": diagnostic_source,
            "start_ms": int(start_ms),
            "end_ms": int(end_ms),
            "keyframe_ms": int(keyframe_ms),
            "sample_interval": sample_interval_seconds,
            "min_segment_seconds": min_segment_ms / 1000,
            "target_segment_seconds": target_segment_ms / 1000,
            "max_segment_seconds": max_segment_ms / 1000,
            "keyframes_per_segment": keyframes_per_segment,
        }
        segment_id = segment_id_for(asset["asset_id"], VIDEO_INTEREST_SEGMENT, locator)
        upsert_segment(conn, segment_id, asset["asset_id"], VIDEO_INTEREST_SEGMENT, locator, index)
        segments.append(ShotRange(index, int(start_ms), int(end_ms), locator))
    return segments


def _extract_interest_sample_frames(
    runner: VideoRunner,
    source_path: Path,
    sample_dir: Path,
    sample_interval_seconds: float,
    duration_ms: int,
) -> list[tuple[int, Path]]:
    method = getattr(runner, "extract_sample_frames", None)
    if callable(method):
        frames = method(source_path, sample_dir, sample_interval_seconds)
        if frames:
            return [(max(0, min(duration_ms, int(ms))), Path(path)) for ms, path in frames if Path(path).exists()]
    sample_dir.mkdir(parents=True, exist_ok=True)
    frames: list[tuple[int, Path]] = []
    interval_ms = max(250, int(sample_interval_seconds * 1000))
    for index, ms in enumerate(range(0, max(duration_ms, 1), interval_ms)):
        target = sample_dir / f"sample_{index + 1:06d}.jpg"
        runner.extract_keyframe(source_path, target, ms)
        frames.append((ms, target))
    return frames


def _normalized_feature_matrix(vectors: list[list[float]]):
    import numpy as np

    matrix = np.asarray(vectors, dtype="float32")
    if matrix.ndim != 2 or matrix.shape[0] == 0:
        return matrix.reshape((0, 0))
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


def _interest_boundaries_from_features(features, frames: list[tuple[int, Path]], duration_ms: int, target_segment_ms: int) -> list[int]:
    if getattr(features, "shape", (0, 0))[0] < 3:
        return []
    try:
        import ruptures as rpt
    except Exception:
        return []
    desired_segments = max(2, int(round(duration_ms / max(target_segment_ms, 1))))
    desired_segments = min(desired_segments, max(2, int(features.shape[0]) - 1))
    n_bkps = max(1, desired_segments - 1)
    try:
        model = rpt.KernelCPD(kernel="linear").fit(features)
        breakpoints = model.predict(n_bkps=n_bkps)
    except Exception:
        try:
            model = rpt.Binseg(model="l2").fit(features)
            breakpoints = model.predict(n_bkps=n_bkps)
        except Exception:
            return []
    boundaries: list[int] = []
    for breakpoint in breakpoints:
        index = int(breakpoint)
        if index <= 0 or index >= len(frames):
            continue
        boundaries.append(max(1, min(duration_ms - 1, int(frames[index][0]))))
    return sorted(set(boundaries))


def _ranges_from_boundaries(boundaries: list[int], duration_ms: int) -> list[tuple[int, int]]:
    output: list[tuple[int, int]] = []
    start = 0
    for boundary in sorted(boundaries):
        boundary = max(start + 1, min(duration_ms, int(boundary)))
        if boundary > start:
            output.append((start, boundary))
        start = boundary
    if duration_ms > start:
        output.append((start, duration_ms))
    return output or [(0, duration_ms)]


def _postprocess_interest_ranges(
    ranges: list[tuple[int, int]],
    duration_ms: int,
    min_segment_ms: int,
    target_segment_ms: int,
    max_segment_ms: int,
) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(ranges):
        start = max(0, min(duration_ms, int(start)))
        end = max(start + 1, min(duration_ms, int(end)))
        if merged and end - start < min_segment_ms:
            prev_start, _prev_end = merged[-1]
            merged[-1] = (prev_start, end)
        else:
            merged.append((start, end))
    if len(merged) > 1 and merged[-1][1] - merged[-1][0] < min_segment_ms:
        last_start, last_end = merged.pop()
        prev_start, _prev_end = merged[-1]
        merged[-1] = (prev_start, last_end)

    split: list[tuple[int, int]] = []
    for start, end in merged or [(0, duration_ms)]:
        if end - start <= max_segment_ms or end - start <= target_segment_ms:
            split.append((start, end))
            continue
        chunk_count = max(1, int(round((end - start) / max(target_segment_ms, 1))))
        chunk_ms = max(min_segment_ms, int((end - start) / chunk_count))
        current = start
        while current < end:
            next_end = min(end, current + chunk_ms)
            if end - next_end < min_segment_ms and split:
                next_end = end
            split.append((current, next_end))
            current = next_end
    return split or [(0, duration_ms)]


def _uniform_ranges(duration_ms: int, target_segment_ms: int) -> list[tuple[int, int]]:
    target_segment_ms = max(1000, int(target_segment_ms))
    ranges: list[tuple[int, int]] = []
    start = 0
    while start < duration_ms:
        end = min(duration_ms, start + target_segment_ms)
        ranges.append((start, end))
        start = end
    return ranges or [(0, duration_ms)]
