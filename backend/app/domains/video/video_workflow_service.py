from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from backend.app.core.config import Settings
from backend.app.dtos.video import VideoProxyResultDto, VideoShotsResultDto, VideoStageResultDto
from backend.app.domains.video.video_commands import VideoProcessCommand, VideoStageCommand
from backend.app.domains.video.video_dtos import VideoAssetRow
from backend.app.domains.video.video_file_service import VideoFileService
from backend.app.domains.video.video_full_processor import process_videos_with_context
from backend.app.domains.video.luts.video_lut_selection import set_video_lut as set_video_lut_metadata
from backend.app.domains.video.segments.video_shots_query import video_shots as query_video_shots
from backend.app.domains.video.video_targets import resolve_video_targets
from backend.app.domains.video.stages.video_stage_processor import process_video_stage_with_context
from backend.app.domains.video.video import lut_status
from backend.app.domains.video.video_workflow_factories import (
    make_video_runner,
    make_workflow_shot_detector,
)
from backend.app.workflow_context import VideoWorkflowContext


class VideoWorkflowService:
    def __init__(
        self,
        *,
        settings: Settings,
        vector_store,
        embedder,
        release_embedder: Callable[[], None],
        ensure_no_active_root_jobs: Callable[..., None],
        require_conn: Callable[[], Any],
        artifact_path: Callable[[Any], Path],
        get_asset: Callable[[str], VideoAssetRow],
    ):
        self.settings = settings
        self.vector_store = vector_store
        self.embedder = embedder
        self.release_embedder = release_embedder
        self._ensure_no_active_root_jobs = ensure_no_active_root_jobs
        self._require_conn = require_conn
        self._artifact_path = artifact_path
        self._get_asset = get_asset
        self._video_files = VideoFileService(
            settings=settings,
            require_conn=require_conn,
            artifact_path=artifact_path,
        )

    def process_videos(
        self,
        command: VideoProcessCommand,
        *,
        runner=None,
    ) -> VideoStageResultDto:
        return process_videos_with_context(
            self._context(),
            command,
            runner=runner,
        )

    def process_video_stage(
        self,
        command: VideoStageCommand,
        *,
        runner=None,
        shot_detector=None,
    ) -> VideoStageResultDto:
        return process_video_stage_with_context(
            self._context(),
            command,
            runner=runner,
            shot_detector=shot_detector,
        )

    def _context(self) -> VideoWorkflowContext:
        return VideoWorkflowContext(
            settings=self.settings,
            vector_store=self.vector_store,
            embedder=self.embedder,
            release_embedder=self.release_embedder,
            ensure_no_active_root_jobs=self._ensure_no_active_root_jobs,
            make_video_runner=self._make_video_runner,
            make_shot_detector=self._make_shot_detector,
            asset_source_path=self._asset_source_path,
            resolve_video_targets=resolve_video_targets,
            video_proxy_path=self._video_proxy_path,
            find_temp_video_proxy=self._find_temp_video_proxy,
            delete_temp_video_proxies_for_asset=self._delete_temp_video_proxies_for_asset,
        )

    def _make_video_runner(self):
        return make_video_runner(self.settings)

    def _make_shot_detector(
        self,
        *,
        detector_name: str | None = None,
        cut_threshold: float | None = None,
        gradual_threshold: float | None = None,
        min_shot_frames: int | None = None,
        merge_gap_frames: int | None = None,
    ):
        return make_workflow_shot_detector(
            self.settings,
            detector_name=detector_name,
            cut_threshold=cut_threshold,
            gradual_threshold=gradual_threshold,
            min_shot_frames=min_shot_frames,
            merge_gap_frames=merge_gap_frames,
        )

    def _asset_source_path(self, root_path: Path, asset: VideoAssetRow) -> Path:
        return self._video_files.asset_source_path(root_path, asset)

    def _video_proxy_path(self, job_id: str, asset_id: str) -> Path:
        return self._video_files.proxy_path(job_id, asset_id)

    def _find_temp_video_proxy(self, asset_id: str) -> Path | None:
        existing = self.video_proxy_file(asset_id)
        if existing:
            return existing[0]
        return self._video_files.find_temp_proxy(asset_id)

    def _delete_temp_video_proxies_for_asset(self, asset_id: str) -> int:
        return self._video_files.delete_temp_proxies_for_asset(asset_id)

    def cleanup_temp_video_proxies(self) -> int:
        return self._video_files.cleanup_temp_proxies()

    def _temp_video_proxy_stats(self) -> tuple[int, int]:
        return self._video_files.temp_proxy_stats()

    def ensure_video_proxy(self, asset_id: str) -> VideoProxyResultDto:
        existing = self.video_proxy_file(asset_id)
        if existing:
            path, _media_type = existing
            return {"asset_id": asset_id, "status": "ready", "cached": True, "size_bytes": path.stat().st_size}
        job = self.process_video_stage(VideoStageCommand(stage="proxy", asset_id=asset_id, limit=1))
        existing = self.video_proxy_file(asset_id)
        return {
            "asset_id": asset_id,
            "status": "ready" if existing else "failed",
            "cached": False,
            "job_id": job.get("job_id"),
            "size_bytes": existing[0].stat().st_size if existing else None,
            "error": None if existing else job.get("error_message") or "video proxy generation failed",
        }

    def video_proxy_file(self, asset_id: str) -> tuple[Path, str] | None:
        return self._video_files.proxy_file(asset_id)

    def video_keyframe_file(self, asset_id: str, segment_id: str | None = None) -> tuple[Path, str] | None:
        return self._video_files.keyframe_file(asset_id, segment_id)

    def video_stream_file(self, asset_id: str) -> tuple[Path, str]:
        return self._video_files.stream_file(asset_id)

    def video_shots(self, asset_id: str) -> VideoShotsResultDto:
        return query_video_shots(
            self._require_conn(),
            asset_id=asset_id,
            model_id=self.embedder.model_id,
            qdrant_collection=self.settings.qdrant_collection,
        )

    def video_lut_status(self) -> dict[str, Any]:
        return lut_status(self.settings.video_lut_dir)

    def set_video_lut(self, asset_id: str, lut_file: str | None) -> dict[str, Any]:
        return set_video_lut_metadata(
            self._require_conn(),
            asset_id=asset_id,
            lut_file=lut_file,
            lut_dir=self.settings.video_lut_dir,
            get_asset=self._get_asset,
        )
