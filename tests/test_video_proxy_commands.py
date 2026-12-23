from __future__ import annotations

import io
from types import SimpleNamespace

from tests.video_fixtures import *


def _tensor_to_without_cuda(torch):
    original = torch.Tensor.to

    def to(tensor, target, *args, **kwargs):
        return tensor if target == "cuda" else original(tensor, target, *args, **kwargs)

    return to


class VideoProxyCommandsTest(unittest.TestCase):
    def test_video_proxy_requires_lut(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            source = base / "clip.mp4"
            source.write_bytes(b"fake video")
            with self.assertRaisesRegex(RuntimeError, "requires a matched or manually selected LUT"):
                render_video_proxy(
                    asset={"asset_id": "asset_1"},
                    source_path=source,
                    proxy_path=base / "proxy.mp4",
                    runner=FakeVideoRunner(),
                    lut=LutMatch("unmatched"),
                    proxy_height=720,
                    cpu_fallback=False,
                )

    def test_builtin_hlg_proxy_can_render_without_cube_lut_path(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            source = base / "clip.mp4"
            source.write_bytes(b"fake video")
            proxy_path = base / "proxy.mp4"
            diagnostics = render_video_proxy(
                asset={"asset_id": "asset_1"},
                source_path=source,
                proxy_path=proxy_path,
                runner=FakeVideoRunner(),
                lut=LutMatch("builtin_hlg_to_rec709", None, "BT.2020 HLG to Rec.709"),
                proxy_height=720,
                cpu_fallback=False,
            )
            self.assertTrue(proxy_path.exists())
            self.assertEqual("fake_gpu", diagnostics["profile"])

    def test_direct_rec709_proxy_can_render_without_cube_lut_path(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            source = base / "clip.mp4"
            source.write_bytes(b"fake video")
            proxy_path = base / "proxy.mp4"
            diagnostics = render_video_proxy(
                asset={"asset_id": "asset_1"},
                source_path=source,
                proxy_path=proxy_path,
                runner=FakeVideoRunner(),
                lut=LutMatch("direct_rec709_proxy", None, "Direct Rec.709 / SDR"),
                proxy_height=720,
                cpu_fallback=False,
            )
            self.assertTrue(proxy_path.exists())
            self.assertEqual("fake_gpu", diagnostics["profile"])

    def test_direct_rec709_proxy_commands_scale_without_lut_filter(self) -> None:
        from backend.app.domains.video.video import LocalVideoRunner

        runner = LocalVideoRunner(ffmpeg_path=Path("ffmpeg"), ffprobe_path=Path("ffprobe"))
        runner._capabilities = FfmpegCapabilities(h264_nvenc=True, cuda=True, scale_cuda=True)  # type: ignore[attr-defined]
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            profile, diagnostics, command = runner._direct_rec709_proxy_commands(  # type: ignore[attr-defined]
                base / "clip.mp4",
                base / "proxy.mp4",
                720,
                False,
            )[0]
            joined = " ".join(command)
            self.assertEqual("direct_rec709_cuda_decode_scale_nvenc", profile)
            self.assertEqual("direct_rec709_proxy", diagnostics["lut"])
            self.assertEqual("hardware", diagnostics["decode"])
            self.assertEqual("gpu", diagnostics["scale"])
            self.assertIn("-hwaccel cuda", joined)
            self.assertIn("scale_cuda=-2:720", joined)
            self.assertNotIn("lut3d", joined)

    def test_builtin_hlg_proxy_commands_default_to_stable_zscale_tonemap(self) -> None:
        from backend.app.domains.video.video import LocalVideoRunner

        runner = LocalVideoRunner(ffmpeg_path=Path("ffmpeg"), ffprobe_path=Path("ffprobe"))
        runner._capabilities = FfmpegCapabilities(  # type: ignore[attr-defined]
            libplacebo=True,
            vulkan=True,
            h264_nvenc=True,
        )
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            profile, diagnostics, command = runner._builtin_hlg_proxy_commands(  # type: ignore[attr-defined]
                base / "clip.mp4",
                base / "proxy.mp4",
                720,
                False,
            )[0]
            joined = " ".join(command)
            self.assertEqual("builtin_hlg_zscale_tonemap_nvenc", profile)
            self.assertEqual("builtin_hlg_to_rec709", diagnostics["lut"])
            self.assertFalse(diagnostics["gpu_lut"])
            self.assertEqual("zscale_tonemap", diagnostics["tone_map"])
            self.assertIn("zscale=pin=bt2020", joined)
            self.assertIn("tonemap=tonemap=hable", joined)
            self.assertIn("h264_nvenc", command)

    def test_builtin_hlg_proxy_commands_can_opt_into_libplacebo_gpu_tonemap(self) -> None:
        from backend.app.domains.video.video import LocalVideoRunner

        runner = LocalVideoRunner(ffmpeg_path=Path("ffmpeg"), ffprobe_path=Path("ffprobe"))
        runner._capabilities = FfmpegCapabilities(  # type: ignore[attr-defined]
            libplacebo=True,
            vulkan=True,
            h264_nvenc=True,
        )
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            with mock.patch.dict(os.environ, {"ARCHIVE_VIDEO_ENABLE_HLG_LIBPLACEBO": "1"}):
                profile, diagnostics, command = runner._builtin_hlg_proxy_commands(  # type: ignore[attr-defined]
                    base / "clip.mp4",
                    base / "proxy.mp4",
                    720,
                    False,
                )[0]
            joined = " ".join(command)
            self.assertEqual("builtin_hlg_libplacebo_vulkan_nvenc", profile)
            self.assertEqual("builtin_hlg_to_rec709", diagnostics["lut"])
            self.assertTrue(diagnostics["gpu_lut"])
            self.assertEqual("libplacebo", diagnostics["tone_map"])
            self.assertIn("libplacebo", joined)
            self.assertIn("color_trc=bt709", joined)

    def test_builtin_hlg_proxy_commands_fallback_to_zscale_tonemap(self) -> None:
        from backend.app.domains.video.video import LocalVideoRunner

        runner = LocalVideoRunner(ffmpeg_path=Path("ffmpeg"), ffprobe_path=Path("ffprobe"))
        runner._capabilities = FfmpegCapabilities(  # type: ignore[attr-defined]
            libplacebo=False,
            vulkan=False,
            h264_nvenc=True,
        )
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            with mock.patch.dict(os.environ, {"ARCHIVE_VIDEO_ALLOW_CPU_PROXY": "1"}):
                profile, diagnostics, command = runner._builtin_hlg_proxy_commands(  # type: ignore[attr-defined]
                    base / "clip.mp4",
                    base / "proxy.mp4",
                    720,
                    False,
                )[0]
            joined = " ".join(command)
            self.assertEqual("builtin_hlg_zscale_tonemap_nvenc", profile)
            self.assertEqual("zscale_tonemap", diagnostics["tone_map"])
            self.assertFalse(diagnostics["gpu_lut"])
            self.assertIn("zscale=pin=bt2020", joined)
            self.assertIn("tin=arib-std-b67", joined)
            self.assertIn("tonemap=tonemap=hable", joined)

    def test_cuda_proxy_batch_keeps_each_nv12_frame_contiguous(self) -> None:
        try:
            import torch
        except ImportError:
            self.skipTest("torch is not installed")
        import numpy as np

        from backend.app import cuda_video_proxy

        width, height = 8, 4

        def yuv422p10_frame(y: int, u: int, v: int) -> bytes:
            planes = [np.full(width * height, y), np.full(width * height // 2, u), np.full(width * height // 2, v)]
            return np.concatenate(planes).astype("<u2").tobytes()

        def to_nv12(frames: list[bytes]) -> bytes:
            return cuda_video_proxy._process_yuv422p10_frames_to_nv12_batch(
                torch,
                torch.nn.functional,
                frames,
                width=width,
                height=height,
                output_width=width,
                output_height=height,
                lut_tensor=None,
                lut={},
            )

        frames = [yuv422p10_frame(300, 600, 450), yuv422p10_frame(700, 420, 560), yuv422p10_frame(512, 512, 512)]
        # 像素计算留在 CPU 上做，让没有显卡的机器也能验证帧排列。
        with (
            mock.patch.object(torch.Tensor, "pin_memory", lambda tensor: tensor),
            mock.patch.object(torch.Tensor, "to", _tensor_to_without_cuda(torch)),
            mock.patch.object(cuda_video_proxy, "_sample_lut", lambda _torch, rgb, _tensor, _lut: rgb),
        ):
            single = [to_nv12([frame]) for frame in frames]
            batched = to_nv12(frames)
        self.assertEqual(3, len(set(single)))
        self.assertEqual({width * height * 3 // 2}, {len(frame) for frame in single})
        self.assertEqual(b"".join(single), batched)

    def test_gpu_proxy_command_contains_lut_and_records_gpu_diagnostics(self) -> None:
        from backend.app.domains.video.video import LocalVideoRunner

        runner = LocalVideoRunner(ffmpeg_path=Path("ffmpeg"), ffprobe_path=Path("ffprobe"))
        runner._capabilities = FfmpegCapabilities(  # type: ignore[attr-defined]
            libplacebo=True,
            libplacebo_cube_lut=True,
            libplacebo_custom_shader=False,
            vulkan=True,
            cuda=True,
            scale_cuda=True,
            h264_nvenc=True,
        )
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            lut = base / "test.cube"
            lut.write_text("TITLE test\n", encoding="utf-8")
            commands = runner._proxy_commands(base / "clip.mp4", base / "proxy.mp4", lut, 720, False)  # type: ignore[attr-defined]
            profile, diagnostics, command = commands[0]
            self.assertEqual("libplacebo_vulkan_nvenc", profile)
            self.assertTrue(diagnostics["gpu_lut"])
            self.assertEqual("gpu", diagnostics["lut"])
            self.assertIn("libplacebo", " ".join(command))
            self.assertIn("test.cube", " ".join(command))
            self.assertIn("h264_nvenc", command)

    def test_libplacebo_custom_shader_profile_uses_generated_hook(self) -> None:
        from backend.app.domains.video.video import LocalVideoRunner

        runner = LocalVideoRunner(ffmpeg_path=Path("ffmpeg"), ffprobe_path=Path("ffprobe"))
        runner._capabilities = FfmpegCapabilities(  # type: ignore[attr-defined]
            libplacebo=True,
            libplacebo_cube_lut=False,
            libplacebo_custom_shader=True,
            vulkan=True,
            cuda=True,
            scale_cuda=True,
            h264_nvenc=True,
        )
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            lut = base / "test.cube"
            lut.write_text(
                "\n".join(["LUT_3D_SIZE 2", "0 0 0", "1 0 0", "0 1 0", "1 1 0", "0 0 1", "1 0 1", "0 1 1", "1 1 1"]),
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"ARCHIVE_VIDEO_ENABLE_LIBPLACEBO_SHADER": "1"}):
                profile, diagnostics, command = runner._proxy_commands(base / "clip.mp4", base / "proxy.mp4", lut, 720, False)[0]  # type: ignore[attr-defined]
            joined = " ".join(command)
            self.assertEqual("libplacebo_shader_vulkan_nvenc", profile)
            self.assertTrue(diagnostics["gpu_lut"])
            self.assertEqual("gpu_shader", diagnostics["lut"])
            self.assertIn("custom_shader_path", joined)
            self.assertIn(".hook", joined)

    def test_current_ffmpeg_without_libplacebo_cube_lut_uses_scale_cuda_before_cpu_lut(self) -> None:
        from backend.app.domains.video.video import LocalVideoRunner

        runner = LocalVideoRunner(ffmpeg_path=Path("ffmpeg"), ffprobe_path=Path("ffprobe"))
        runner._capabilities = FfmpegCapabilities(  # type: ignore[attr-defined]
            libplacebo=True,
            libplacebo_cube_lut=False,
            libplacebo_custom_shader=False,
            vulkan=True,
            cuda=True,
            scale_cuda=True,
            h264_nvenc=True,
        )
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            lut = base / "test.cube"
            lut.write_text("TITLE test\n", encoding="utf-8")
            profile, diagnostics, command = runner._proxy_commands(base / "clip.mp4", base / "proxy.mp4", lut, 720, False)[0]  # type: ignore[attr-defined]
            joined = " ".join(command)
            self.assertEqual("cuda_decode_scale_cuda_then_cpu_lut_nvenc", profile)
            self.assertFalse(diagnostics["gpu_lut"])
            self.assertEqual("gpu", diagnostics["scale"])
            self.assertLess(joined.index("scale_cuda"), joined.index("lut3d"))
            self.assertIn("-hwaccel_output_format cuda", joined)
            self.assertIn("format=nv12", joined)

    def test_cpu_decode_upload_scale_cuda_fallback_exists_without_cpu_scale_by_default(self) -> None:
        from backend.app.domains.video.video import LocalVideoRunner

        runner = LocalVideoRunner(ffmpeg_path=Path("ffmpeg"), ffprobe_path=Path("ffprobe"))
        runner._capabilities = FfmpegCapabilities(  # type: ignore[attr-defined]
            libplacebo=False,
            cuda=True,
            scale_cuda=True,
            h264_nvenc=True,
        )
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            lut = base / "test.cube"
            lut.write_text("TITLE test\n", encoding="utf-8")
            commands = runner._proxy_commands(base / "clip.mp4", base / "proxy.mp4", lut, 720, False)  # type: ignore[attr-defined]
            profiles = [profile for profile, _diag, _command in commands]
            self.assertIn("cpu_decode_upload_scale_cuda_then_cpu_lut_nvenc", profiles)
            self.assertNotIn("cpu_scale_then_cpu_lut_nvenc", profiles)
            upload_profile, diagnostics, command = commands[1]
            self.assertEqual("cpu_decode_upload_scale_cuda_then_cpu_lut_nvenc", upload_profile)
            self.assertEqual("software", diagnostics["decode"])
            joined = " ".join(command)
            self.assertIn("format=nv12,hwupload_cuda", joined)
            self.assertIn("hwdownload,format=nv12", joined)

    def test_cpu_scale_proxy_requires_explicit_env_flag(self) -> None:
        from backend.app.domains.video.video import LocalVideoRunner

        runner = LocalVideoRunner(ffmpeg_path=Path("ffmpeg"), ffprobe_path=Path("ffprobe"))
        runner._capabilities = FfmpegCapabilities(  # type: ignore[attr-defined]
            libplacebo=False,
            cuda=True,
            h264_nvenc=True,
        )
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            lut = base / "test.cube"
            lut.write_text("TITLE test\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"ARCHIVE_VIDEO_ALLOW_CPU_PROXY": "1"}):
                commands = runner._proxy_commands(base / "clip.mp4", base / "proxy.mp4", lut, 720, False)  # type: ignore[attr-defined]
            profiles = [profile for profile, _diag, _command in commands]
            self.assertIn("cpu_scale_then_cpu_lut_nvenc", profiles)

    def test_native_worker_path_points_to_repo_native_build(self) -> None:
        from backend.app.domains.video.video_worker_config import native_video_worker_path

        expected = (Path(__file__).resolve().parents[1] / "native" / "video_worker" / "build" / "Release" / "archive-video-worker.exe").resolve()
        self.assertEqual(expected, native_video_worker_path())

    def test_native_worker_env_prefers_ffmpeg_binary_directory_for_dlls(self) -> None:
        from backend.app.domains.video.video_native_worker_runner import native_worker_subprocess_env

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            ffmpeg_dir = base / "ffmpeg-bin"
            ffmpeg_dir.mkdir()
            ffmpeg_exe = ffmpeg_dir / "ffmpeg.exe"
            ffmpeg_exe.write_bytes(b"fake")
            conda_bin = base / "conda" / "Library" / "bin"
            conda_bin.mkdir(parents=True)
            with mock.patch("backend.app.domains.video.video_native_worker_runner.sys.prefix", str(base / "conda")):
                with mock.patch.dict(os.environ, {"PATH": f"{conda_bin}{os.pathsep}C:\\Windows\\System32"}):
                    env = native_worker_subprocess_env(str(ffmpeg_exe))

        entries = env["PATH"].split(os.pathsep)
        self.assertEqual(str(ffmpeg_dir.resolve()), entries[0])
        self.assertEqual(str(conda_bin.resolve()), entries[1])

    def test_native_worker_env_resolves_bare_ffmpeg_command_before_conda_dlls(self) -> None:
        from backend.app.domains.video.video_native_worker_runner import native_worker_subprocess_env

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            ffmpeg_dir = base / "ffmpeg-bin"
            ffmpeg_dir.mkdir()
            ffmpeg_exe = ffmpeg_dir / "ffmpeg.exe"
            ffmpeg_exe.write_bytes(b"fake")
            conda_bin = base / "conda" / "Library" / "bin"
            conda_bin.mkdir(parents=True)
            with mock.patch("backend.app.domains.video.video_native_worker_runner.sys.prefix", str(base / "conda")):
                with mock.patch("backend.app.domains.video.video_native_worker_runner.shutil.which", return_value=str(ffmpeg_exe)):
                    with mock.patch.dict(os.environ, {"PATH": str(conda_bin)}):
                        env = native_worker_subprocess_env("ffmpeg")

        entries = env["PATH"].split(os.pathsep)
        self.assertEqual(str(ffmpeg_dir.resolve()), entries[0])
        self.assertEqual(str(conda_bin.resolve()), entries[1])

    def test_missing_native_worker_falls_back_to_python_proxy_without_env_flag(self) -> None:
        from backend.app.domains.video.video import LocalVideoRunner

        runner = LocalVideoRunner(ffmpeg_path=Path("ffmpeg"), ffprobe_path=Path("ffprobe"))
        runner.probe = lambda _source: VideoMetadata(codec="hevc", width=3840, height=2160, pix_fmt="yuv422p10le")  # type: ignore[method-assign]
        runner._render_native_worker_proxy = mock.Mock(side_effect=RuntimeError("native video worker is not built: missing"))  # type: ignore[method-assign]
        runner._proxy_commands = mock.Mock(  # type: ignore[method-assign]
            return_value=[
                (
                    "fallback_ffmpeg_proxy",
                    {"decode": "software", "lut": "cpu", "scale": "software", "encode": "h264", "gpu_lut": False},
                    ["ffmpeg", "-fake"],
                )
            ]
        )
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            source = base / "clip.mp4"
            source.write_bytes(b"fake")
            lut = base / "test.cube"
            lut.write_text("TITLE test\n", encoding="utf-8")
            with mock.patch("backend.app.domains.video.video_runner.subprocess.run", return_value=SimpleNamespace(returncode=0, stderr="", stdout="")):
                with mock.patch("backend.app.domains.video.video_runner.os.replace"):
                    diagnostics = runner.render_proxy(source, base / "proxy.mp4", LutMatch("matched", lut, "test"), height=720, cpu_fallback=False)

        self.assertEqual("fallback_ffmpeg_proxy", diagnostics["profile"])
        self.assertIn("native video worker is not built", diagnostics["fallback_errors"])

    def test_native_worker_encoder_failure_falls_back_to_python_proxy_without_env_flag(self) -> None:
        from backend.app.domains.video.video import LocalVideoRunner

        runner = LocalVideoRunner(ffmpeg_path=Path("ffmpeg"), ffprobe_path=Path("ffprobe"))
        runner.probe = lambda _source: VideoMetadata(codec="hevc", width=3840, height=2160, pix_fmt="yuv422p10le")  # type: ignore[method-assign]
        runner._render_native_worker_proxy = mock.Mock(  # type: ignore[method-assign]
            side_effect=RuntimeError("avcodec_open2 h264_nvenc failed: Function not implemented")
        )
        runner._proxy_commands = mock.Mock(  # type: ignore[method-assign]
            return_value=[
                (
                    "fallback_ffmpeg_proxy",
                    {"decode": "software", "lut": "cpu", "scale": "software", "encode": "h264", "gpu_lut": False},
                    ["ffmpeg", "-fake"],
                )
            ]
        )
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            source = base / "clip.mp4"
            source.write_bytes(b"fake")
            lut = base / "test.cube"
            lut.write_text("TITLE test\n", encoding="utf-8")
            with mock.patch("backend.app.domains.video.video_runner.subprocess.run", return_value=SimpleNamespace(returncode=0, stderr="", stdout="")):
                with mock.patch("backend.app.domains.video.video_runner.os.replace"):
                    diagnostics = runner.render_proxy(source, base / "proxy.mp4", LutMatch("matched", lut, "test"), height=720, cpu_fallback=False)

        self.assertEqual("fallback_ffmpeg_proxy", diagnostics["profile"])
        self.assertIn("h264_nvenc failed", diagnostics["fallback_errors"])

    def test_native_worker_success_does_not_fall_back_after_diagnostic_logging(self) -> None:
        from backend.app.domains.video.video import LocalVideoRunner

        runner = LocalVideoRunner(ffmpeg_path=Path("ffmpeg"), ffprobe_path=Path("ffprobe"))
        runner.probe = lambda _source: VideoMetadata(codec="hevc", width=3840, height=2160, pix_fmt="yuv422p10le")  # type: ignore[method-assign]
        def native_success(_source, target, _lut_path, _metadata, _height, **_kwargs):
            target.write_bytes(b"native proxy")
            return {
                "profile": "native_cuda_worker",
                "decode": "libavcodec_cpu_mt",
                "lut": "cuda",
                "scale": "cuda",
                "encode": "libavcodec_nvenc",
                "gpu_lut": True,
                "fps": "48.50",
            }

        runner._render_native_worker_proxy = mock.Mock(side_effect=native_success)  # type: ignore[method-assign]
        runner._proxy_commands = mock.Mock(return_value=[])  # type: ignore[method-assign]
        runner._write_proxy_attempt_log = mock.Mock()  # type: ignore[method-assign]
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            source = base / "clip.mp4"
            source.write_bytes(b"fake")
            lut = base / "test.cube"
            lut.write_text("TITLE test\n", encoding="utf-8")
            diagnostics = runner.render_proxy(source, base / "proxy.mp4", LutMatch("matched", lut, "test"), height=720, cpu_fallback=False)

        self.assertEqual("native_cuda_worker", diagnostics["profile"])
        self.assertEqual("48.50", diagnostics["fps"])
        runner._proxy_commands.assert_not_called()  # type: ignore[attr-defined]

    def test_runner_uses_temp_work_dir_and_log_dir_for_proxy_residue(self) -> None:
        from backend.app.domains.video.video import LocalVideoRunner

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            work_dir = base / "temp" / "video_proxy_work"
            log_dir = base / "logs" / "video_proxy_attempts"
            runner = LocalVideoRunner(ffmpeg_path=Path("ffmpeg"), ffprobe_path=Path("ffprobe"), work_dir=work_dir, attempt_log_dir=log_dir)
            runner.probe = lambda _source: VideoMetadata(codec="hevc", width=3840, height=2160, pix_fmt="yuv422p10le")  # type: ignore[method-assign]

            def native_success(_source, target, _lut_path, _metadata, _height, **_kwargs):
                target.write_bytes(b"native proxy")
                return {"profile": "native_cuda_worker", "decode": "cpu", "lut": "cuda", "scale": "cuda", "encode": "nvenc", "gpu_lut": True}

            runner._render_native_worker_proxy = mock.Mock(side_effect=native_success)  # type: ignore[method-assign]
            source = base / "clip.mp4"
            source.write_bytes(b"fake")
            lut = base / "test.cube"
            lut.write_text("TITLE test\n", encoding="utf-8")
            target = base / "derived" / "video_proxies" / "asset_1.mp4"

            runner.render_proxy(source, target, LutMatch("matched", lut, "test"), height=720, cpu_fallback=False)

            self.assertTrue(target.exists())
            self.assertFalse(any(target.parent.glob("*.tmp.mp4")))
            self.assertTrue(log_dir.exists())
            self.assertTrue(any(work_dir.rglob("*")))

    def test_native_worker_strict_mode_preserves_hard_failure(self) -> None:
        from backend.app.domains.video.video import LocalVideoRunner

        runner = LocalVideoRunner(ffmpeg_path=Path("ffmpeg"), ffprobe_path=Path("ffprobe"))
        runner.probe = lambda _source: VideoMetadata(codec="hevc", width=3840, height=2160, pix_fmt="yuv422p10le")  # type: ignore[method-assign]
        runner._render_native_worker_proxy = mock.Mock(side_effect=RuntimeError("native worker exploded"))  # type: ignore[method-assign]
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            source = base / "clip.mp4"
            source.write_bytes(b"fake")
            lut = base / "test.cube"
            lut.write_text("TITLE test\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"ARCHIVE_VIDEO_STRICT_NATIVE_WORKER": "1"}):
                with self.assertRaisesRegex(RuntimeError, "strict native worker mode"):
                    runner.render_proxy(source, base / "proxy.mp4", LutMatch("matched", lut, "test"), height=720, cpu_fallback=False)

    def test_native_and_cuda_batch_defaults_are_conservative(self) -> None:
        from backend.app.cuda_video_proxy import _cuda_proxy_batch_size
        from backend.app.domains.video.video_worker_config import (
            native_worker_batch_size,
            native_worker_encoder_pool_frames,
            native_worker_pipeline_depth,
        )

        with mock.patch.dict(
            os.environ,
            {
                "ARCHIVE_NATIVE_VIDEO_BATCH_SIZE": "",
                "ARCHIVE_NATIVE_VIDEO_PIPELINE_DEPTH": "",
                "ARCHIVE_NATIVE_VIDEO_ENCODER_POOL_FRAMES": "",
                "ARCHIVE_CUDA_PROXY_BATCH_SIZE": "",
            },
        ):
            self.assertEqual(2, native_worker_batch_size(3840, 2160))
            self.assertEqual(4, native_worker_batch_size(1920, 1080))
            self.assertEqual(8, native_worker_batch_size(1280, 720))
            self.assertEqual(2, native_worker_pipeline_depth(2))
            self.assertEqual(2, native_worker_pipeline_depth(4))
            self.assertEqual(1, native_worker_pipeline_depth(8))
            self.assertEqual(6, native_worker_encoder_pool_frames(2, 2))
            self.assertEqual(10, native_worker_encoder_pool_frames(4, 2))
            self.assertEqual(10, native_worker_encoder_pool_frames(8, 1))
            self.assertEqual(2, _cuda_proxy_batch_size(3840, 2160))
            self.assertEqual(4, _cuda_proxy_batch_size(1920, 1080))
            self.assertEqual(8, _cuda_proxy_batch_size(1280, 720))

    def test_ffmpeg_proxy_command_terminates_on_cancel(self) -> None:
        from backend.app.domains.video.video_proxy_cancel import VideoProxyCancelled
        from backend.app.domains.video.video_runner import _run_proxy_command

        class FakeProcess:
            def __init__(self) -> None:
                self.returncode = None
                self.terminated = False
                self.killed = False

            def poll(self):
                return self.returncode

            def terminate(self) -> None:
                self.terminated = True
                self.returncode = -15

            def kill(self) -> None:
                self.killed = True
                self.returncode = -9

            def wait(self, timeout=None):
                return self.returncode

            def communicate(self, timeout=None):
                return ("", "")

        process = FakeProcess()
        with mock.patch("backend.app.domains.video.video_runner.subprocess.Popen", return_value=process):
            with self.assertRaises(VideoProxyCancelled):
                _run_proxy_command(["ffmpeg", "-fake"], cancel_check=lambda: True)

        self.assertTrue(process.terminated)

    def test_native_worker_terminates_on_cancel(self) -> None:
        from backend.app.domains.video.video_native_worker_runner import render_native_worker_proxy
        from backend.app.domains.video.video_proxy_cancel import VideoProxyCancelled

        class FakeProcess:
            def __init__(self) -> None:
                self.stdout = io.StringIO("")
                self.stderr = io.StringIO("")
                self.returncode = None
                self.terminated = False

            def poll(self):
                return self.returncode

            def terminate(self) -> None:
                self.terminated = True
                self.returncode = -15

            def kill(self) -> None:
                self.returncode = -9

            def wait(self, timeout=None):
                return self.returncode

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            worker = base / "archive-video-worker.exe"
            worker.write_bytes(b"fake worker")
            process = FakeProcess()
            checks = {"count": 0}

            def cancel_after_start() -> bool:
                checks["count"] += 1
                return checks["count"] > 1

            with mock.patch("backend.app.domains.video.video_native_worker_runner.native_video_worker_path", return_value=worker):
                with mock.patch("backend.app.domains.video.video_native_worker_runner.subprocess.Popen", return_value=process):
                    with self.assertRaises(VideoProxyCancelled):
                        render_native_worker_proxy(
                            ffmpeg_path="ffmpeg",
                            source=base / "clip.mp4",
                            target=base / "proxy.mp4",
                            lut_path=base / "lut.cube",
                            metadata=VideoMetadata(width=3840, height=2160, pix_fmt="yuv422p10le", fps=25.0),
                            height=720,
                            cancel_check=cancel_after_start,
                        )

            request = json.loads((base / "native_video_worker_job.json").read_text(encoding="utf-8"))

        self.assertTrue(process.terminated)
        self.assertEqual(2, request["batch_size"])
        self.assertEqual(2, request["pipeline_depth"])
        self.assertEqual(6, request["encoder_pool_frames"])

    def test_cuda_proxy_checks_cancel_before_importing_torch(self) -> None:
        from backend.app.cuda_video_proxy import render_cuda_yuv422p10_proxy
        from backend.app.domains.video.video_proxy_cancel import VideoProxyCancelled

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            with self.assertRaises(VideoProxyCancelled):
                render_cuda_yuv422p10_proxy(
                    ffmpeg_path="ffmpeg",
                    source=base / "clip.mp4",
                    target=base / "proxy.mp4",
                    lut_path=base / "lut.cube",
                    input_width=3840,
                    input_height=2160,
                    output_height=720,
                    input_fps=25.0,
                    cancel_check=lambda: True,
                )


if __name__ == "__main__":
    unittest.main()
