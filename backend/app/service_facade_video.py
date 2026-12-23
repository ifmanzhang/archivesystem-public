from __future__ import annotations

from pathlib import Path

from .dtos.asset import AssetPublic
from .dtos.video import VideoProxyResultDto, VideoShotsResultDto, VideoStageResultDto
from .domains.video.video_commands import VideoProcessCommand, VideoStageCommand


class ArchiveServiceVideoFacadeMixin:
    def process_videos(self, command: VideoProcessCommand, *, runner=None) -> VideoStageResultDto:
        return self._video_workflow_service().process_videos(command, runner=runner)

    def process_video_stage(
        self,
        command: VideoStageCommand,
        *,
        runner=None,
        shot_detector=None,
    ) -> VideoStageResultDto:
        return self._video_workflow_service().process_video_stage(
            command,
            runner=runner,
            shot_detector=shot_detector,
        )

    def cleanup_temp_video_proxies(self) -> int:
        return self._video_workflow_service().cleanup_temp_video_proxies()

    def ensure_video_proxy(self, asset_id: str) -> VideoProxyResultDto:
        return self._video_workflow_service().ensure_video_proxy(asset_id)

    def video_proxy_file(self, asset_id: str) -> tuple[Path, str] | None:
        return self._video_workflow_service().video_proxy_file(asset_id)

    def video_keyframe_file(self, asset_id: str, segment_id: str | None = None) -> tuple[Path, str] | None:
        return self._video_workflow_service().video_keyframe_file(asset_id, segment_id)

    def video_stream_file(self, asset_id: str) -> tuple[Path, str]:
        return self._video_workflow_service().video_stream_file(asset_id)

    def video_shots(self, asset_id: str) -> VideoShotsResultDto:
        return self._video_workflow_service().video_shots(asset_id)

    def video_lut_status(self) -> dict[str, object]:
        return self._video_workflow_service().video_lut_status()

    def set_video_lut(self, asset_id: str, lut_file: str | None) -> AssetPublic:
        return self._video_workflow_service().set_video_lut(asset_id, lut_file)

    def _temp_video_proxy_stats(self) -> tuple[int, int]:
        return self._video_workflow_service()._temp_video_proxy_stats()
