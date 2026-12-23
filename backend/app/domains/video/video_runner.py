from __future__ import annotations

import json
import hashlib
import os
from pathlib import Path
import subprocess
import time
from types import SimpleNamespace
from typing import Callable

from backend.app.domains.video.video_dtos import VideoStageProgressEvent
from backend.app.domains.video.video_ffmpeg_probe import load_ffmpeg_capabilities
from backend.app.domains.video.video_ffmpeg_probe import write_proxy_attempt_log
from backend.app.domains.video.video_frame_sampling import detect_content_shots
from backend.app.domains.video.video_frame_sampling import extract_sample_frames as extract_video_sample_frames
from backend.app.domains.video.luts.video_luts import (
    LutMatch,
    is_builtin_hlg_to_rec709 as _is_builtin_hlg_to_rec709,
    is_direct_rec709_proxy as _is_direct_rec709_proxy,
    proxy_color_transform_available as _proxy_color_transform_available,
)
from backend.app.domains.video.video_models import FfmpegCapabilities, ProxyDiagnostics, ShotRange, VideoMetadata
from backend.app.domains.video.video_native_worker_runner import render_native_worker_proxy
from backend.app.domains.video.video_proxy_cancel import (
    VideoProxyCancelCheck,
    VideoProxyCancelled,
    check_video_proxy_cancelled,
    terminate_process,
    torch_cuda_memory_snapshot,
)
from backend.app.domains.video.proxy.video_proxy_command_builder import ProxyCommandBuilder
from backend.app.domains.video.video_probe import probe_video
from backend.app.domains.video.keyframes.video_keyframe_runner import extract_keyframe as extract_video_keyframe
from backend.app.domains.video.keyframes.video_keyframe_runner import extract_keyframe_lut as extract_video_keyframe_lut


class LocalVideoRunner:
    def __init__(self, *, ffmpeg_path: Path | None, ffprobe_path: Path | None, work_dir: Path | None = None, attempt_log_dir: Path | None = None):
        self.ffmpeg_path = str(ffmpeg_path or "ffmpeg")
        self.ffprobe_path = str(ffprobe_path or "ffprobe")
        self.work_dir = work_dir
        self.attempt_log_dir = attempt_log_dir
        self._capabilities: FfmpegCapabilities | None = None

    def probe(self, source: Path) -> VideoMetadata:
        return probe_video(self.ffprobe_path, source)

    def extract_sample_frames(self, source: Path, target_dir: Path, sample_interval_seconds: float) -> list[tuple[int, Path]]:
        return extract_video_sample_frames(self.ffmpeg_path, source, target_dir, sample_interval_seconds)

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
    ) -> ProxyDiagnostics:
        check_video_proxy_cancelled(cancel_check)
        if not _proxy_color_transform_available(lut):
            raise RuntimeError("video proxy requires a matched or manually selected LUT")
        target.parent.mkdir(parents=True, exist_ok=True)
        work_dir = self._work_dir_for(target)
        attempt_dir = self._attempt_log_dir(target)
        tmp = work_dir / f"{target.stem}.tmp{target.suffix}"
        if tmp.exists():
            tmp.unlink()
        errors: list[str] = []
        metadata = self.probe(source)
        use_native_worker = os.getenv("ARCHIVE_VIDEO_DISABLE_NATIVE_WORKER", "0").strip().lower() not in {
            "1",
            "true",
            "yes",
            "on",
        }
        strict_native_worker = os.getenv("ARCHIVE_VIDEO_STRICT_NATIVE_WORKER", "0").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        if lut.lut_path and use_native_worker and metadata.width and metadata.height and (metadata.pix_fmt or "").lower() == "yuv422p10le":
            try:
                check_video_proxy_cancelled(cancel_check)
                diagnostics = self._render_native_worker_proxy(
                    source,
                    tmp,
                    lut.lut_path,
                    metadata,
                    height,
                    work_dir=work_dir,
                    progress_callback=progress_callback,
                    cancel_check=cancel_check,
                )
                if not tmp.exists():
                    raise RuntimeError("native video worker completed without proxy output")
                os.replace(tmp, target)
                self._write_proxy_attempt_log(
                    attempt_dir,
                    "native_cuda_worker",
                    ["archive-video-worker", "<job.json>"],
                    source,
                    target,
                    "success",
                    json.dumps(diagnostics, ensure_ascii=False),
                )
                return {**diagnostics, "proxy_action": "rendered", "gpu_memory_before": "", "gpu_memory_after": "", "cancelled": False}
            except VideoProxyCancelled:
                if tmp.exists():
                    tmp.unlink()
                self._write_proxy_attempt_log(
                    attempt_dir,
                    "native_cuda_worker",
                    ["archive-video-worker", "<job.json>"],
                    source,
                    target,
                    "cancelled",
                    "cancelled by job lifecycle request",
                )
                raise
            except Exception as exc:
                if tmp.exists():
                    tmp.unlink()
                message = str(exc)
                self._write_proxy_attempt_log(
                    attempt_dir,
                    "native_cuda_worker",
                    ["archive-video-worker", "<job.json>"],
                    source,
                    target,
                    "failed",
                    message[-4000:],
                )
                errors.append(f"native_cuda_worker: {message[-1000:] if message else 'failed'}")
                if strict_native_worker:
                    raise RuntimeError(
                        "native video worker failed and strict native worker mode is enabled; "
                        "unset ARCHIVE_VIDEO_STRICT_NATIVE_WORKER to allow ffmpeg fallback. "
                        + " | ".join(errors)
                    ) from exc
        use_archive_cuda = os.getenv("ARCHIVE_VIDEO_DISABLE_ARCHIVE_CUDA_PROXY", "0").strip().lower() not in {
            "1",
            "true",
            "yes",
            "on",
        }
        if lut.lut_path and use_archive_cuda and metadata.width and metadata.height and (metadata.pix_fmt or "").lower() == "yuv422p10le":
            try:
                from backend.app.cuda_video_proxy import render_cuda_yuv422p10_proxy

                gpu_memory_before = torch_cuda_memory_snapshot()
                check_video_proxy_cancelled(cancel_check)
                result = render_cuda_yuv422p10_proxy(
                    ffmpeg_path=self.ffmpeg_path,
                    source=source,
                    target=tmp,
                    lut_path=lut.lut_path,
                    input_width=metadata.width,
                    input_height=metadata.height,
                    output_height=height,
                    input_fps=metadata.fps or 25.0,
                    cancel_check=cancel_check,
                )
                if not tmp.exists():
                    raise RuntimeError("archive cuda proxy completed without proxy output")
                os.replace(tmp, target)
                gpu_memory_after = torch_cuda_memory_snapshot()
                self._write_proxy_attempt_log(
                    attempt_dir,
                    "archive_cuda_yuv422p10_nvenc",
                    ["archive_cuda_yuv422p10_nvenc", "<source>", "<target>"],
                    source,
                    target,
                    "success",
                    f"frames={result.frames} fps={result.fps:.2f} output={result.output_width}x{result.output_height} "
                    f"batch={result.batch_size} gpu_before={gpu_memory_before} gpu_after={gpu_memory_after}",
                )
                return {
                    "profile": "archive_cuda_yuv422p10_nvenc",
                    "decode": "software_raw_yuv422p10",
                    "lut": "torch_cuda",
                    "scale": "torch_cuda",
                    "encode": "nvenc",
                    "gpu_lut": True,
                    "fps": f"{result.fps:.2f}",
                    "frames": str(result.frames),
                    "output": f"{result.output_width}x{result.output_height}",
                    "batch_size": str(result.batch_size),
                    "fallback_errors": "",
                    "proxy_action": "rendered",
                    "gpu_memory_before": gpu_memory_before,
                    "gpu_memory_after": gpu_memory_after,
                    "cancelled": False,
                }
            except VideoProxyCancelled:
                self._write_proxy_attempt_log(
                    attempt_dir,
                    "archive_cuda_yuv422p10_nvenc",
                    ["archive_cuda_yuv422p10_nvenc", "<source>", "<target>"],
                    source,
                    target,
                    "cancelled",
                    "cancelled by job lifecycle request",
                )
                raise
            except Exception as exc:
                message = str(exc)
                self._write_proxy_attempt_log(
                    attempt_dir,
                    "archive_cuda_yuv422p10_nvenc",
                    ["archive_cuda_yuv422p10_nvenc", "<source>", "<target>"],
                    source,
                    target,
                    "failed",
                    message[-4000:],
                )
                errors.append(f"archive_cuda_yuv422p10_nvenc: {message[-1000:] if message else 'failed'}")
        commands = (
            self._builtin_hlg_proxy_commands(source, tmp, height, cpu_fallback)
            if _is_builtin_hlg_to_rec709(lut)
            else self._direct_rec709_proxy_commands(source, tmp, height, cpu_fallback)
            if _is_direct_rec709_proxy(lut)
            else self._proxy_commands(source, tmp, lut.lut_path, height, cpu_fallback)
        )
        for profile, diagnostics, command in commands:
            check_video_proxy_cancelled(cancel_check)
            self._write_proxy_attempt_log(attempt_dir, profile, command, source, tmp, "start", "")
            try:
                result = _run_proxy_command(command, cancel_check=cancel_check)
            except VideoProxyCancelled:
                if tmp.exists():
                    tmp.unlink()
                self._write_proxy_attempt_log(attempt_dir, profile, command, source, tmp, "cancelled", "cancelled by job lifecycle request")
                raise
            if result.returncode == 0:
                os.replace(tmp, target)
                self._write_proxy_attempt_log(attempt_dir, profile, command, source, tmp, "success", "")
                return {
                    **diagnostics,
                    "profile": profile,
                    "fallback_errors": " | ".join(errors[-3:]),
                    "proxy_action": "rendered",
                    "gpu_memory_before": "",
                    "gpu_memory_after": "",
                    "cancelled": False,
                }
            if tmp.exists():
                tmp.unlink()
            message = (result.stderr or result.stdout or "").strip()
            self._write_proxy_attempt_log(attempt_dir, profile, command, source, tmp, f"failed:{result.returncode}", message[-4000:])
            errors.append(f"{profile}: {message[-1000:] if message else 'ffmpeg failed'}")
        raise RuntimeError("ffmpeg proxy render failed; " + " | ".join(errors))

    def _render_native_worker_proxy(
        self,
        source: Path,
        target: Path,
        lut_path: Path,
        metadata: VideoMetadata,
        height: int,
        *,
        work_dir: Path | None = None,
        progress_callback: Callable[[VideoStageProgressEvent], None] | None = None,
        cancel_check: VideoProxyCancelCheck = None,
    ) -> ProxyDiagnostics:
        return render_native_worker_proxy(
            ffmpeg_path=self.ffmpeg_path,
            source=source,
            target=target,
            lut_path=lut_path,
            metadata=metadata,
            height=height,
            work_dir=work_dir,
            progress_callback=progress_callback,
            cancel_check=cancel_check,
        )

    def _write_proxy_attempt_log(
        self,
        directory: Path,
        profile: str,
        command: list[str],
        source: Path,
        target: Path,
        status: str,
        detail: str,
    ) -> None:
        write_proxy_attempt_log(
            directory,
            profile=profile,
            command=command,
            source=source,
            target=target,
            status=status,
            detail=detail,
        )

    def capabilities(self) -> FfmpegCapabilities:
        if self._capabilities is not None:
            return self._capabilities
        self._capabilities = load_ffmpeg_capabilities(self.ffmpeg_path)
        return self._capabilities

    def _work_dir_for(self, target: Path) -> Path:
        if self.work_dir is None:
            return target.parent
        digest = hashlib.sha256(str(target.resolve()).encode("utf-8")).hexdigest()[:16]
        work_dir = self.work_dir / f"{target.stem}-{digest}"
        work_dir.mkdir(parents=True, exist_ok=True)
        return work_dir

    def _attempt_log_dir(self, target: Path) -> Path:
        return self.attempt_log_dir or target.parent

    def _proxy_command_builder(self) -> ProxyCommandBuilder:
        return ProxyCommandBuilder(ffmpeg_path=self.ffmpeg_path, capabilities=self.capabilities)

    def _builtin_hlg_proxy_commands(
        self,
        source: Path,
        target: Path,
        height: int,
        cpu_fallback: bool,
    ) -> list[tuple[str, ProxyDiagnostics, list[str]]]:
        return self._proxy_command_builder()._builtin_hlg_proxy_commands(source, target, height, cpu_fallback)

    def _direct_rec709_proxy_commands(
        self,
        source: Path,
        target: Path,
        height: int,
        cpu_fallback: bool,
    ) -> list[tuple[str, ProxyDiagnostics, list[str]]]:
        return self._proxy_command_builder()._direct_rec709_proxy_commands(source, target, height, cpu_fallback)

    def _proxy_commands(
        self,
        source: Path,
        target: Path,
        lut_path: Path,
        height: int,
        cpu_fallback: bool,
    ) -> list[tuple[str, ProxyDiagnostics, list[str]]]:
        return self._proxy_command_builder()._proxy_commands(source, target, lut_path, height, cpu_fallback)
    def detect_shots(self, source: Path) -> list[ShotRange]:
        duration_ms = max(1, int((self.probe(source).duration or 1.0) * 1000))
        return detect_content_shots(source, duration_ms)

    def extract_keyframe(self, source: Path, target: Path, ms: int) -> None:
        extract_video_keyframe(self.ffmpeg_path, source, target, ms)

    def extract_keyframe_lut(self, source: Path, target: Path, ms: int, lut: LutMatch) -> ProxyDiagnostics:
        return extract_video_keyframe_lut(self.ffmpeg_path, source, target, ms, lut)


def _run_proxy_command(command: list[str], *, cancel_check: VideoProxyCancelCheck):
    if cancel_check is None:
        return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        while process.poll() is None:
            check_video_proxy_cancelled(cancel_check)
            time.sleep(0.25)
        stdout, stderr = process.communicate()
        return SimpleNamespace(returncode=process.returncode, stdout=stdout, stderr=stderr)
    except VideoProxyCancelled:
        terminate_process(process)
        try:
            process.communicate(timeout=1.0)
        except Exception:
            pass
        raise
