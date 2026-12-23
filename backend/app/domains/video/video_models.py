from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

from backend.app.domains.video.video_dtos import VideoProxyDiagnostic, VideoSegmentLocator, VideoStageProgressEvent
from backend.app.domains.video.luts.video_luts import LutMatch
from backend.app.domains.video.video_proxy_cancel import VideoProxyCancelCheck


VIDEO_PROXY_TYPE = "video_proxy"
VIDEO_KEYFRAME_TYPE = "video_keyframe"
VIDEO_SHOT_SEGMENT = "video_shot"
VIDEO_INTEREST_SEGMENT = "video_interest_segment"
VIDEO_KEYFRAME_SEGMENT = "video_keyframe"


@dataclass(frozen=True)
class VideoMetadata:
    codec: str | None = None
    duration: float | None = None
    fps: float | None = None
    width: int | None = None
    height: int | None = None
    pix_fmt: str | None = None
    color_primaries: str | None = None
    transfer_characteristics: str | None = None
    matrix_coefficients: str | None = None
    bit_depth: int | None = None
    profile: str | None = None

    def as_metadata(self) -> dict[str, str]:
        output: dict[str, str] = {}
        for key, value in self.__dict__.items():
            if value not in (None, ""):
                output[key] = str(value)
        return output


@dataclass(frozen=True)
class FfmpegCapabilities:
    libplacebo: bool = False
    libplacebo_cube_lut: bool = False
    libplacebo_custom_shader: bool = False
    vulkan: bool = False
    cuda: bool = False
    scale_cuda: bool = False
    h264_nvenc: bool = False
    hevc_nvenc: bool = False


ProxyDiagnostics = VideoProxyDiagnostic


@dataclass(frozen=True)
class ShotRange:
    shot_index: int
    start_ms: int
    end_ms: int
    locator: VideoSegmentLocator | None = None

    @property
    def keyframe_ms(self) -> int:
        if self.locator and self.locator.get("keyframe_ms") is not None:
            try:
                return int(self.locator["keyframe_ms"])
            except Exception:
                pass
        return max(self.start_ms, int((self.start_ms + self.end_ms) / 2))


class VideoRunner(Protocol):
    def probe(self, source: Path) -> VideoMetadata: ...

    def render_proxy(
        self,
        source: Path,
        target: Path,
        lut: LutMatch,
        *,
        height: int,
        cpu_fallback: bool,
        progress_callback: Callable[[VideoStageProgressEvent], None] | None = None,
        cancel_check: VideoProxyCancelCheck = None,
    ) -> ProxyDiagnostics: ...

    def extract_keyframe(self, source: Path, target: Path, ms: int) -> None: ...


class ShotDetector(Protocol):
    name: str

    def detect(self, source: Path, metadata: VideoMetadata) -> list[ShotRange]: ...
