from __future__ import annotations

from pathlib import Path
from typing import Callable

from backend.app.domains.video.video_models import FfmpegCapabilities, ProxyDiagnostics
from backend.app.domains.video.proxy.video_proxy_profiles_hlg import builtin_hlg_proxy_commands
from backend.app.domains.video.proxy.video_proxy_profiles_lut import manual_cube_lut_proxy_commands
from backend.app.domains.video.proxy.video_proxy_profiles_rec709 import direct_rec709_proxy_commands


class ProxyCommandBuilder:
    def __init__(self, *, ffmpeg_path: str, capabilities: Callable[[], FfmpegCapabilities]):
        self.ffmpeg_path = ffmpeg_path
        self._capabilities = capabilities

    def capabilities(self) -> FfmpegCapabilities:
        return self._capabilities()

    def _builtin_hlg_proxy_commands(
        self,
        source: Path,
        target: Path,
        height: int,
        cpu_fallback: bool,
    ) -> list[tuple[str, ProxyDiagnostics, list[str]]]:
        return builtin_hlg_proxy_commands(
            ffmpeg_path=self.ffmpeg_path,
            caps=self.capabilities(),
            source=source,
            target=target,
            height=height,
            cpu_fallback=cpu_fallback,
        )

    def _direct_rec709_proxy_commands(
        self,
        source: Path,
        target: Path,
        height: int,
        cpu_fallback: bool,
    ) -> list[tuple[str, ProxyDiagnostics, list[str]]]:
        return direct_rec709_proxy_commands(
            ffmpeg_path=self.ffmpeg_path,
            caps=self.capabilities(),
            source=source,
            target=target,
            height=height,
            cpu_fallback=cpu_fallback,
        )

    def _proxy_commands(
        self,
        source: Path,
        target: Path,
        lut_path: Path,
        height: int,
        cpu_fallback: bool,
    ) -> list[tuple[str, ProxyDiagnostics, list[str]]]:
        return manual_cube_lut_proxy_commands(
            ffmpeg_path=self.ffmpeg_path,
            caps=self.capabilities(),
            source=source,
            target=target,
            lut_path=lut_path,
            height=height,
            cpu_fallback=cpu_fallback,
        )
