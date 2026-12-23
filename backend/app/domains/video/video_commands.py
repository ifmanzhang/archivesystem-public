from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Self


@dataclass(frozen=True, slots=True, kw_only=True)
class _VideoCommand:
    root_id: str | None = None
    folder_path: str | None = None
    asset_id: str | None = None
    asset_ids: tuple[str, ...] = ()
    limit: int | None = None
    force: bool = False
    shot_detector: str | None = None
    cut_threshold: float | None = None
    gradual_threshold: float | None = None
    min_shot_frames: int | None = None
    merge_gap_frames: int | None = None
    sample_interval_seconds: float | None = None
    min_segment_seconds: float | None = None
    target_segment_seconds: float | None = None
    max_segment_seconds: float | None = None
    keyframes_per_segment: int | None = None
    job_id: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "asset_ids", tuple(self.asset_ids or ()))

    @classmethod
    def from_request(cls, payload: Any, *, job_id: str | None = None) -> Self:
        return cls(**_request_fields(payload, job_id=job_id))

    @classmethod
    def for_retry(
        cls,
        options: dict[str, Any],
        *,
        root_id: str | None,
        asset_ids: list[str],
        job_id: str,
    ) -> Self:
        return cls(**_retry_fields(options, root_id=root_id, asset_ids=asset_ids, job_id=job_id))

    def target_asset_ids(self) -> list[str] | None:
        return list(self.asset_ids) or None

    def with_job_id(self, job_id: str) -> Self:
        return replace(self, job_id=job_id)

    def job_options(self) -> dict[str, Any]:
        return {
            "root_id": self.root_id,
            "folder_path": self.folder_path,
            "asset_id": self.asset_id,
            "limit": self.limit,
            "force": self.force,
            "shot_detector": self.shot_detector,
            "cut_threshold": self.cut_threshold,
            "gradual_threshold": self.gradual_threshold,
            "min_shot_frames": self.min_shot_frames,
            "merge_gap_frames": self.merge_gap_frames,
            "sample_interval_seconds": self.sample_interval_seconds,
            "min_segment_seconds": self.min_segment_seconds,
            "target_segment_seconds": self.target_segment_seconds,
            "max_segment_seconds": self.max_segment_seconds,
            "keyframes_per_segment": self.keyframes_per_segment,
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class VideoProcessCommand(_VideoCommand):
    pass


@dataclass(frozen=True, slots=True, kw_only=True)
class VideoStageCommand(_VideoCommand):
    stage: str

    @classmethod
    def from_request(
        cls,
        stage: str,
        payload: Any,
        *,
        job_id: str | None = None,
    ) -> VideoStageCommand:
        return cls(stage=stage, **_request_fields(payload, job_id=job_id))

    @classmethod
    def for_retry(
        cls,
        stage: str,
        options: dict[str, Any],
        *,
        root_id: str | None,
        asset_ids: list[str],
        job_id: str,
    ) -> VideoStageCommand:
        return cls(
            stage=stage,
            **_retry_fields(options, root_id=root_id, asset_ids=asset_ids, job_id=job_id),
        )

    @property
    def normalized_stage(self) -> str:
        return self.stage.strip().lower().replace("-", "_")

    def job_options(self) -> dict[str, Any]:
        return {"stage": self.stage, **_VideoCommand.job_options(self)}


def _request_fields(payload: Any, *, job_id: str | None) -> dict[str, Any]:
    return {
        "root_id": payload.root_id,
        "folder_path": payload.folder_path,
        "asset_id": payload.asset_id,
        "limit": payload.limit,
        "force": payload.force,
        "shot_detector": payload.shot_detector,
        "cut_threshold": payload.cut_threshold,
        "gradual_threshold": payload.gradual_threshold,
        "min_shot_frames": payload.min_shot_frames,
        "merge_gap_frames": payload.merge_gap_frames,
        "sample_interval_seconds": payload.sample_interval_seconds,
        "min_segment_seconds": payload.min_segment_seconds,
        "target_segment_seconds": payload.target_segment_seconds,
        "max_segment_seconds": payload.max_segment_seconds,
        "keyframes_per_segment": payload.keyframes_per_segment,
        "job_id": job_id,
    }


def _retry_fields(
    options: dict[str, Any],
    *,
    root_id: str | None,
    asset_ids: list[str],
    job_id: str,
) -> dict[str, Any]:
    return {
        "root_id": root_id,
        "folder_path": options.get("folder_path"),
        "asset_ids": tuple(asset_ids),
        "force": bool(options.get("force", False)),
        "shot_detector": options.get("shot_detector"),
        "cut_threshold": options.get("cut_threshold"),
        "gradual_threshold": options.get("gradual_threshold"),
        "min_shot_frames": options.get("min_shot_frames"),
        "merge_gap_frames": options.get("merge_gap_frames"),
        "sample_interval_seconds": options.get("sample_interval_seconds"),
        "min_segment_seconds": options.get("min_segment_seconds"),
        "target_segment_seconds": options.get("target_segment_seconds"),
        "max_segment_seconds": options.get("max_segment_seconds"),
        "keyframes_per_segment": options.get("keyframes_per_segment"),
        "job_id": job_id,
    }
