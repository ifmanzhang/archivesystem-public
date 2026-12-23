from __future__ import annotations

from pathlib import Path
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]


class WindowsNativeContractTest(unittest.TestCase):
    def test_docker_deployment_files_are_removed(self) -> None:
        self.assertFalse((REPO_ROOT / "docker-compose.yml").exists())
        self.assertFalse((REPO_ROOT / "backend" / "Dockerfile").exists())
        self.assertFalse((REPO_ROOT / "frontend" / "Dockerfile").exists())

    def test_qdrant_config_is_local_and_telemetry_disabled(self) -> None:
        config = (REPO_ROOT / "config" / "qdrant.yaml").read_text(encoding="utf-8")
        self.assertIn("host: 127.0.0.1", config)
        self.assertIn("telemetry_disabled: true", config)
        self.assertIn("archive_data/qdrant_storage", config)

    def test_no_embedding_export_api_is_declared(self) -> None:
        main_py = (REPO_ROOT / "backend" / "app" / "main.py").read_text(encoding="utf-8")
        self.assertNotIn("/api/embeddings", main_py)
        self.assertNotIn("with_vector=True", main_py)
        self.assertNotIn('"with_vector": True', main_py)

    def test_windows_start_script_launches_desktop_window_by_default(self) -> None:
        start_script = (REPO_ROOT / "scripts" / "windows" / "start.ps1").read_text(encoding="utf-8")
        self.assertIn("archivesystem-desktop.exe", start_script)
        self.assertIn("Tauri + React independent desktop executable", start_script)
        self.assertIn("does not open the default web browser", start_script)
        self.assertNotIn("--app=$uiUrl", start_script)
        self.assertNotIn("--host 0.0.0.0", start_script)

    def test_desktop_backend_uses_the_canonical_python_package(self) -> None:
        startup = (
            REPO_ROOT / "src-tauri" / "src" / "service_runtime" / "startup.rs"
        ).read_text(encoding="utf-8")

        self.assertIn('.current_dir(root)', startup)
        self.assertIn('"backend.app.main:app"', startup)
        self.assertNotIn('root.join("backend")', startup)
        self.assertNotIn('"app.main:app"', startup)

    def test_windows_native_folder_picker_endpoint_exists(self) -> None:
        roots_py = (REPO_ROOT / "backend" / "app" / "routes" / "roots.py").read_text(encoding="utf-8")
        root_directory_service_py = (
            REPO_ROOT / "backend" / "app" / "domains" / "roots" / "root_directory_service.py"
        ).read_text(encoding="utf-8")
        frontend_picker_sources = "\n".join(
            [
                (REPO_ROOT / "frontend" / "src" / "App.tsx").read_text(encoding="utf-8"),
                (REPO_ROOT / "frontend" / "src" / "hooks" / "useRootImport.ts").read_text(encoding="utf-8"),
                (REPO_ROOT / "frontend" / "src" / "hooks" / "useRelink.ts").read_text(encoding="utf-8"),
                (REPO_ROOT / "frontend" / "src" / "hooks" / "useCopyVerify.ts").read_text(encoding="utf-8"),
            ]
        )
        self.assertIn("/api/filesystem/pick-directory", roots_py)
        self.assertIn("filedialog.askdirectory", root_directory_service_py)
        self.assertIn("systemApi.pickDirectory", frontend_picker_sources)
        self.assertIn("runtime.pickDirectories", frontend_picker_sources)

    def test_tauri_desktop_shell_is_declared_without_vector_export(self) -> None:
        tauri_config = (REPO_ROOT / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8")
        tauri_src = REPO_ROOT / "src-tauri" / "src"
        tauri_runtime_sources = "\n".join(
            path.read_text(encoding="utf-8")
            for path in [
                tauri_src / "lib.rs",
                tauri_src / "commands.rs",
                tauri_src / "desktop_config.rs",
                tauri_src / "desktop_window.rs",
                tauri_src / "service_runtime.rs",
            ]
        )
        package_json = (REPO_ROOT / "frontend" / "package.json").read_text(encoding="utf-8")
        runtime_ts = (REPO_ROOT / "frontend" / "src" / "runtime.ts").read_text(encoding="utf-8")
        self.assertIn('"identifier": "local.archivesystem.desktop"', tauri_config)
        self.assertIn("start_services", tauri_runtime_sources)
        self.assertIn("stop_services", tauri_runtime_sources)
        self.assertIn("pick_directory", tauri_runtime_sources)
        self.assertIn("pick_directories", tauri_runtime_sources)
        self.assertIn("open_reports_folder", tauri_runtime_sources)
        self.assertIn("127.0.0.1", tauri_runtime_sources)
        self.assertIn("tauri:dev", package_json)
        self.assertIn("http://127.0.0.1:8001", runtime_ts)
        self.assertNotIn("/api/embeddings", tauri_runtime_sources)

    def test_desktop_shutdown_requires_explicit_process_ownership(self) -> None:
        process_identity = (
            REPO_ROOT / "src-tauri" / "src" / "process_runtime" / "process_identity.rs"
        ).read_text(encoding="utf-8")
        process_shutdown = (
            REPO_ROOT / "src-tauri" / "src" / "process_runtime" / "shutdown.rs"
        ).read_text(encoding="utf-8")
        service_shutdown = (
            REPO_ROOT / "src-tauri" / "src" / "service_runtime" / "shutdown.rs"
        ).read_text(encoding="utf-8")
        stop_script = (REPO_ROOT / "scripts" / "windows" / "stop.ps1").read_text(encoding="utf-8")
        start_script = (REPO_ROOT / "scripts" / "windows" / "start.ps1").read_text(encoding="utf-8")

        self.assertIn("creation_time_100ns", process_identity)
        self.assertIn("terminate_process_if_matches", process_identity)
        self.assertIn("SkipIdentityMismatch", process_identity)
        self.assertNotIn("stop_untracked_port_processes", process_shutdown)
        self.assertNotIn("stop_untracked_port_processes", service_shutdown)
        self.assertNotIn("Stop-LoopbackListener", stop_script)
        self.assertNotIn("taskkill", stop_script.lower())
        self.assertNotIn('Get-Process -Name "archivesystem-desktop"', start_script)
        self.assertIn("process.StartTime.ToFileTimeUtc()", stop_script)
        self.assertIn("process.CloseMainWindow()", stop_script)
        self.assertIn("process.WaitForExit(40000)", stop_script)
        self.assertIn("unverified process; it was left untouched", stop_script)

    def test_tauri_dev_vite_uses_verified_process_ownership(self) -> None:
        helper = (REPO_ROOT / "scripts" / "windows" / "process_ownership.ps1").read_text(
            encoding="utf-8"
        )
        before_dev = (REPO_ROOT / "scripts" / "windows" / "tauri_before_dev.ps1").read_text(
            encoding="utf-8"
        )
        stop_dev = (REPO_ROOT / "scripts" / "windows" / "stop_desktop_dev.ps1").read_text(
            encoding="utf-8"
        )

        self.assertIn("Write-OwnedProcessRecord", helper)
        self.assertIn("creation_time_100ns", helper)
        self.assertIn("command_line", helper)
        self.assertIn("record.owner", helper)
        self.assertIn("Get-LoopbackListeningProcessIds", helper)
        self.assertIn("Stop-VerifiedOwnedOrphanPortProcess", helper)
        self.assertNotIn("taskkill", helper.lower())
        self.assertIn("Start-Process", before_dev)
        self.assertIn("-OwnerProcessId $PID", before_dev)
        self.assertIn("Wait-ForOwnedArchiveSystemVite", before_dev)
        self.assertNotIn("npm run dev", before_dev)
        self.assertNotIn("reusing it", before_dev)
        self.assertIn("Stop-VerifiedOwnedOrphanPortProcess", stop_dev)
        self.assertIn("process or ownership record remains", stop_dev)

    def test_native_player_mpv_launch_is_diagnosable(self) -> None:
        native_player_dir = REPO_ROOT / "src-tauri" / "src" / "native_player"
        mpv_rs = (native_player_dir / "mpv.rs").read_text(encoding="utf-8")
        lifecycle_rs = (native_player_dir / "lifecycle.rs").read_text(encoding="utf-8")
        self.assertIn("mpv-native.log", mpv_rs)
        self.assertIn("mpv-native-launch.log", mpv_rs)
        self.assertIn("ARCHIVE_MPV_USE_CONFIG", mpv_rs)
        self.assertIn("\"d3d11\"", mpv_rs)
        self.assertIn("\"gpu-next\"", mpv_rs)
        self.assertIn("mpv exited before IPC ready", lifecycle_rs)
        self.assertIn("self.close();", lifecycle_rs)

    def test_native_player_lut_resolver_includes_builtin_luts(self) -> None:
        luts_rs = (REPO_ROOT / "src-tauri" / "src" / "native_player" / "luts.rs").read_text(encoding="utf-8")
        self.assertIn("archive_data", luts_rs)
        self.assertIn("video_luts", luts_rs)
        self.assertIn("backend", luts_rs)
        self.assertIn("builtin", luts_rs)
        self.assertIn("manual_lut_can_resolve_builtin_lut_files", luts_rs)


if __name__ == "__main__":
    unittest.main()
