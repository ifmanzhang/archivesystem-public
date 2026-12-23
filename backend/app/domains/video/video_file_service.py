from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from backend.app.core.config import Settings
from backend.app.domains.storage.storage_health import temp_video_proxy_stats
from backend.app.domains.video.video_files import (
    asset_source_path,
    cleanup_temp_video_proxies,
    delete_temp_video_proxies_for_asset,
    find_temp_video_proxy,
    video_artifact_file,
    video_proxy_path,
    video_stream_file as resolve_video_stream_file,
)
from backend.app.domains.video.video_dtos import VideoAssetRow
from backend.app.domains.video.video_models import VIDEO_KEYFRAME_TYPE, VIDEO_PROXY_TYPE


class VideoFileService:
    def __init__(
        self,
        *,
        settings: Settings,
        require_conn: Callable[[], Any],
        artifact_path: Callable[[Any], Path],
    ):
        self.settings = settings
        self.require_conn = require_conn
        self.artifact_path = artifact_path

    def asset_source_path(self, root_path: Path, asset: VideoAssetRow) -> Path:
        return asset_source_path(root_path, asset)

    def proxy_path(self, job_id: str, asset_id: str) -> Path:
        return video_proxy_path(self.settings.temp_dir, job_id, asset_id)

    def find_temp_proxy(self, asset_id: str) -> Path | None:
        return find_temp_video_proxy(self.settings.temp_dir, asset_id)

    def delete_temp_proxies_for_asset(self, asset_id: str) -> int:
        return delete_temp_video_proxies_for_asset(self.settings.temp_dir, asset_id)

    def cleanup_temp_proxies(self) -> int:
        return cleanup_temp_video_proxies(self.settings.temp_dir)

    def temp_proxy_stats(self) -> tuple[int, int]:
        return temp_video_proxy_stats(self.settings)

    def proxy_file(self, asset_id: str) -> tuple[Path, str] | None:
        return video_artifact_file(
            self.require_conn(),
            artifact_path=self.artifact_path,
            asset_id=asset_id,
            artifact_type=VIDEO_PROXY_TYPE,
            media_type="video/mp4",
        )

    def keyframe_file(self, asset_id: str, segment_id: str | None = None) -> tuple[Path, str] | None:
        return video_artifact_file(
            self.require_conn(),
            artifact_path=self.artifact_path,
            asset_id=asset_id,
            artifact_type=VIDEO_KEYFRAME_TYPE,
            media_type="image/jpeg",
            segment_id=segment_id,
        )

    def stream_file(self, asset_id: str) -> tuple[Path, str]:
        return resolve_video_stream_file(self.require_conn(), asset_id)
