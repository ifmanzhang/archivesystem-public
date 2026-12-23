from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]


class ToolchainContractTest(unittest.TestCase):
    def test_language_toolchains_are_exactly_pinned(self) -> None:
        self.assertEqual("3.12.13", (REPO_ROOT / ".python-version").read_text(encoding="utf-8").strip())
        self.assertEqual("20.20.2", (REPO_ROOT / ".node-version").read_text(encoding="utf-8").strip())

        environment_lines = {line.strip() for line in (REPO_ROOT / "environment.yml").read_text(encoding="utf-8").splitlines()}
        self.assertIn("- python=3.12.13", environment_lines)
        self.assertIn("- nodejs=20.20.2", environment_lines)
        self.assertIn("- win-64", environment_lines)
        self.assertIn("- setuptools<82", environment_lines)

        rust_toolchain = tomllib.loads((REPO_ROOT / "rust-toolchain.toml").read_text(encoding="utf-8"))
        self.assertEqual("1.95.0", rust_toolchain["toolchain"]["channel"])
        self.assertEqual("minimal", rust_toolchain["toolchain"]["profile"])
        self.assertEqual(["rustfmt"], rust_toolchain["toolchain"]["components"])
        self.assertEqual(["x86_64-pc-windows-msvc"], rust_toolchain["toolchain"]["targets"])

        frontend_package = json.loads((REPO_ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
        self.assertEqual("npm@10.8.2", frontend_package["packageManager"])

    def test_windows_setup_uses_the_requested_environment_and_dev_profile(self) -> None:
        setup = (REPO_ROOT / "scripts" / "windows" / "setup.ps1").read_text(encoding="utf-8")

        self.assertIn("[switch]$Dev", setup)
        self.assertIn("[switch]$RecreateEnvironment", setup)
        self.assertIn('$env:PYTHONNOUSERSITE = "1"', setup)
        self.assertIn('$DependencyProfile = if ($Dev) { "dev" } else { "runtime" }', setup)
        self.assertIn('Join-Path $PSScriptRoot "install-locked-environment.ps1"', setup)
        self.assertIn("-RecreateEnvironment:$RecreateEnvironment", setup)
        self.assertNotIn("conda env create", setup)
        self.assertNotIn("conda env update", setup)
        self.assertNotIn("python -m pip install -r", setup)
        self.assertNotIn("install-cuda-pytorch.ps1", setup)
        self.assertIn('npm --prefix (Join-Path $RepoRoot "frontend") ci --no-audit', setup)
        self.assertIn("run test:install-browser", setup)
        self.assertNotIn('npm --prefix (Join-Path $RepoRoot "frontend") install --no-audit', setup)
        self.assertIn("function Assert-NativeCommandSucceeded", setup)
        for checked_step in (
            'Assert-NativeCommandSucceeded "Install frontend dependencies with npm ci" $LASTEXITCODE',
            'Assert-NativeCommandSucceeded "Install Playwright Chromium" $LASTEXITCODE',
            'Assert-NativeCommandSucceeded "Build frontend" $LASTEXITCODE',
            'Assert-NativeCommandSucceeded "Check Tauri CLI version" $LASTEXITCODE',
        ):
            self.assertIn(checked_step, setup)

        self.assertIn("Get-Command rustup -ErrorAction SilentlyContinue", setup)
        self.assertIn("toolchain install $ExpectedRustVersion --profile minimal --component rustfmt", setup)
        self.assertIn("--target $ExpectedRustTarget", setup)
        self.assertIn("run $ExpectedRustVersion rustc --version", setup)
        self.assertIn("run $ExpectedRustVersion cargo --version", setup)
        self.assertIn("run $ExpectedRustVersion rustfmt --version", setup)
        self.assertIn("target list --installed --toolchain $ExpectedRustVersion", setup)
        self.assertNotIn('Write-Warning "Rust/Cargo was not found', setup)

    def test_windows_tool_artifacts_are_immutable_and_sha256_pinned(self) -> None:
        manifest = json.loads((REPO_ROOT / "config" / "windows-tool-artifacts.json").read_text(encoding="utf-8"))
        self.assertEqual(1, manifest["schema_version"])
        self.assertEqual("windows-x86_64", manifest["platform"])
        artifacts = {artifact["id"]: artifact for artifact in manifest["artifacts"]}
        self.assertEqual({"7zip", "qdrant", "exiftool", "mpv"}, set(artifacts))

        expected = {
            "7zip": (
                "26.02",
                "7z2602-x64.exe",
                "6745fa76dc2ea031596d8678f6f6b99c3c1b435b4164a63485adbbc7b8d82ef0",
            ),
            "qdrant": (
                "v1.17.1",
                "qdrant-x86_64-pc-windows-msvc.zip",
                "fe28df5993a9f9830b1e7290e2e341becf3c91366941b73b4322a05e4f91585c",
            ),
            "exiftool": (
                "13.58",
                "exiftool-13.58_64.zip",
                "fd3b407a01e6ffc6160f2d5fde5ff0c003f6c4c2ba85eee1ce8928ccb51fa3e6",
            ),
            "mpv": (
                "20260517",
                "mpv-x86_64-v3-20260517-git-059bc70.7z",
                "ab37b26985862427a3c15562f5e5dfba8a85f602bc73afc8e72734667ce39b4a",
            ),
        }
        for artifact_id, (version, file_name, sha256) in expected.items():
            artifact = artifacts[artifact_id]
            self.assertEqual(version, artifact["version"])
            self.assertEqual(file_name, artifact["file_name"])
            self.assertEqual(sha256, artifact["sha256"])
            self.assertRegex(artifact["sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(artifact["url"].startswith("https://"))
            self.assertTrue(artifact["sha256_source"].startswith("https://"))
            self.assertNotIn("/latest", artifact["url"])
            self.assertIn(version.removeprefix("v"), artifact["url"])

    def test_windows_tool_downloads_verify_before_install_and_track_receipts(self) -> None:
        setup = (REPO_ROOT / "scripts" / "windows" / "setup.ps1").read_text(encoding="utf-8")
        sevenzip = (REPO_ROOT / "scripts" / "windows" / "install-7zip.ps1").read_text(encoding="utf-8")
        helper = (REPO_ROOT / "scripts" / "windows" / "tool-artifacts.ps1").read_text(encoding="utf-8")

        self.assertNotIn("Invoke-WebRequest", setup)
        self.assertNotIn("Invoke-RestMethod", setup)
        self.assertNotIn("releases/latest", setup)
        self.assertNotIn('$MpvRelease = "latest"', setup)
        self.assertNotIn("Invoke-WebRequest", sevenzip)
        self.assertIn("Get-VerifiedToolArtifact", setup)
        self.assertIn("Get-VerifiedToolArtifact", sevenzip)
        self.assertIn("Test-ToolArtifactReceipt", setup)
        self.assertIn("Write-ToolArtifactReceipt", setup)
        self.assertIn("Test-ToolArtifactReceipt", sevenzip)
        self.assertIn("Write-ToolArtifactReceipt", sevenzip)
        self.assertIn("[Guid]::NewGuid()", sevenzip)
        self.assertNotIn('Join-Path $DownloadDir "7zip-install"', sevenzip)
        self.assertIn("Could not clean the isolated 7zip staging directory", sevenzip)
        self.assertIn("Test-ToolArtifactIntegrityFailure -Exception $_.Exception", setup)
        self.assertIn("could not be quarantined safely", setup)
        self.assertIn("Reset-ManagedDirectory -Path $ExifToolDir -AllowedRoot $ToolsRoot", setup)
        self.assertIn("Invoke-WebRequest", helper)
        self.assertIn('$partialPath = "$targetPath.partial"', helper)
        self.assertIn("Assert-ToolArtifactSha256 -Path $partialPath -Artifact $Artifact", helper)
        self.assertIn("installed_tree_sha256", helper)
        self.assertIn("Move-Item -LiteralPath $partialPath -Destination $targetPath", helper)
        self.assertIn("Remove-Item -LiteralPath $targetPath -Force", helper)
        self.assertIn("tools/exiftool/", (REPO_ROOT / ".gitignore").read_text(encoding="utf-8"))

    def test_corrupted_tool_cache_is_deleted_and_fails_hard(self) -> None:
        powershell = shutil.which("powershell.exe") or shutil.which("powershell")
        self.assertIsNotNone(powershell, "Windows PowerShell is required by the supported setup workflow")
        assert powershell is not None

        expected_sha256 = hashlib.sha256(b"expected artifact").hexdigest()
        helper_path = REPO_ROOT / "scripts" / "windows" / "tool-artifacts.ps1"
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_path = Path(temp_dir) / "fixture.bin"
            cache_path.write_bytes(b"corrupted artifact")
            Path(f"{cache_path}.partial").write_bytes(b"stale partial artifact")
            escaped_helper = str(helper_path).replace("'", "''")
            escaped_temp = temp_dir.replace("'", "''")
            escaped_cache = str(cache_path).replace("'", "''")
            command = (
                f". '{escaped_helper}'; "
                "$artifact=[pscustomobject]@{id='fixture'; version='1'; file_name='fixture.bin'; "
                f"url='https://example.invalid/fixture.bin'; sha256='{expected_sha256}'; "
                "sha256_source='https://example.invalid/checksums.txt'}; "
                "try { Get-VerifiedToolArtifact -Artifact $artifact "
                f"-DownloadDirectory '{escaped_temp}' | Out-Null; exit 10 }} "
                "catch { "
                "if (!(Test-ToolArtifactIntegrityFailure -Exception $_.Exception)) { exit 11 }; "
                f"if (Test-Path -LiteralPath '{escaped_cache}') {{ exit 12 }}; "
                f"if (Test-Path -LiteralPath '{escaped_cache}.partial') {{ exit 13 }}; "
                "exit 0 }"
            )
            result = subprocess.run(
                [powershell, "-NoProfile", "-NonInteractive", "-Command", command],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(0, result.returncode, result.stderr or result.stdout)

    def test_tool_receipts_detect_installed_sidecar_drift(self) -> None:
        powershell = shutil.which("powershell.exe") or shutil.which("powershell")
        self.assertIsNotNone(powershell, "Windows PowerShell is required by the supported setup workflow")
        assert powershell is not None

        helper_path = REPO_ROOT / "scripts" / "windows" / "tool-artifacts.ps1"
        with tempfile.TemporaryDirectory() as temp_dir:
            install_dir = Path(temp_dir) / "tool"
            install_dir.mkdir()
            executable = install_dir / "tool.exe"
            sidecar = install_dir / "tool.dll"
            receipt = Path(temp_dir) / "receipt.json"
            executable.write_bytes(b"executable")
            sidecar.write_bytes(b"sidecar")
            escaped_helper = str(helper_path).replace("'", "''")
            escaped_executable = str(executable).replace("'", "''")
            escaped_sidecar = str(sidecar).replace("'", "''")
            escaped_receipt = str(receipt).replace("'", "''")
            command = (
                f". '{escaped_helper}'; "
                "$artifact=[pscustomobject]@{id='fixture'; version='1'; file_name='fixture.zip'; "
                "url='https://example.invalid/fixture.zip'; sha256='" + "0" * 64 + "'; "
                "sha256_source='https://example.invalid/checksums.txt'}; "
                f"Write-ToolArtifactReceipt -Artifact $artifact -ReceiptPath '{escaped_receipt}' "
                f"-InstalledFile '{escaped_executable}'; "
                f"if (!(Test-ToolArtifactReceipt -Artifact $artifact -ReceiptPath '{escaped_receipt}' "
                f"-InstalledFile '{escaped_executable}')) {{ exit 10 }}; "
                f"[IO.File]::WriteAllText('{escaped_sidecar}', 'tampered'); "
                f"if (Test-ToolArtifactReceipt -Artifact $artifact -ReceiptPath '{escaped_receipt}' "
                f"-InstalledFile '{escaped_executable}') {{ exit 11 }}; exit 0"
            )
            result = subprocess.run(
                [powershell, "-NoProfile", "-NonInteractive", "-Command", command],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(0, result.returncode, result.stderr or result.stdout)

    def test_cuda_pytorch_is_owned_by_the_complete_hash_locks(self) -> None:
        installer = REPO_ROOT / "scripts" / "windows" / "install-cuda-pytorch.ps1"
        self.assertFalse(installer.exists(), "the unlocked second pip install path must stay retired")

        environment_installer = (REPO_ROOT / "scripts" / "windows" / "install-locked-environment.ps1").read_text(encoding="utf-8")
        self.assertIn("conda-win-64.lock", environment_installer)
        self.assertIn("requirements-windows.lock.txt", environment_installer)
        self.assertIn("requirements-dev-windows.lock.txt", environment_installer)
        self.assertIn("--require-hashes --no-deps --only-binary=:all:", environment_installer)
        self.assertGreaterEqual(environment_installer.count("--override-channels --channel conda-forge"), 2)
        self.assertIn("scripts\\check_dependency_locks.py", environment_installer)
        self.assertIn("-RecreateEnvironment", environment_installer)
        self.assertIn("Refusing to install ArchiveSystem into the Conda base environment", environment_installer)
        self.assertIn("Refusing to recreate the Conda root environment", environment_installer)
        self.assertIn("Refusing to recreate the currently active Conda environment", environment_installer)
        self.assertIn("conda info --json", environment_installer)
        self.assertIn("$CondaInfo.root_prefix", environment_installer)
        self.assertIn("$CondaInfo.active_prefix", environment_installer)
        self.assertIn("$env:CONDA_PREFIX", environment_installer)
        self.assertIn("conda remove --prefix $EnvironmentPath", environment_installer)
        self.assertNotIn("conda remove -n $EnvName", environment_installer)
        self.assertNotIn("conda env update", environment_installer)
        self.assertNotIn("--force-reinstall", environment_installer)

    def test_openclip_download_fails_fast_and_cleans_up(self) -> None:
        downloader = (REPO_ROOT / "scripts" / "windows" / "download-openclip.ps1").read_text(encoding="utf-8")

        self.assertIn('$env:PYTHONNOUSERSITE = "1"', downloader)
        self.assertIn("if ($LASTEXITCODE -ne 0)", downloader)
        self.assertIn("failed with exit code $LASTEXITCODE", downloader)
        self.assertIn("} finally {", downloader)

    def test_verification_rejects_toolchain_and_lock_drift(self) -> None:
        verify = (REPO_ROOT / "scripts" / "windows" / "verify.ps1").read_text(encoding="utf-8")

        self.assertIn('Join-Path $repoRoot ".python-version"', verify)
        self.assertIn('Join-Path $repoRoot ".node-version"', verify)
        self.assertIn('Join-Path $repoRoot "rust-toolchain.toml"', verify)
        self.assertIn('$env:PYTHONNOUSERSITE = "1"', verify)
        self.assertIn("python scripts/check_dependency_locks.py", verify)
        self.assertIn("--installed --profile $DependencyProfile", verify)
        self.assertIn("Repository verification requires the dev dependency profile", verify)
        self.assertIn("import sys; print(sys.prefix)", verify)
        self.assertIn("$expectedEnvironmentPrefix", verify)
        self.assertIn("$actualEnvironmentPrefix", verify)
        self.assertIn("python -m pip check", verify)
        self.assertIn("cargo check --locked --manifest-path src-tauri/Cargo.toml", verify)
        self.assertIn("cargo test --locked --manifest-path src-tauri/Cargo.toml", verify)

    def test_toolchain_powershell_scripts_parse(self) -> None:
        powershell = shutil.which("powershell.exe") or shutil.which("powershell")
        self.assertIsNotNone(powershell, "Windows PowerShell is required by the supported setup workflow")
        assert powershell is not None

        for relative_path in (
            "scripts/windows/setup.ps1",
            "scripts/windows/install-7zip.ps1",
            "scripts/windows/install-locked-environment.ps1",
            "scripts/windows/download-openclip.ps1",
            "scripts/windows/tool-artifacts.ps1",
            "scripts/windows/verify.ps1",
        ):
            path = REPO_ROOT / relative_path
            escaped_path = str(path).replace("'", "''")
            command = (
                "$tokens=$null; $errors=$null; "
                f"[System.Management.Automation.Language.Parser]::ParseFile('{escaped_path}', "
                "[ref]$tokens, [ref]$errors) | Out-Null; "
                "if ($errors.Count -gt 0) { $errors | ForEach-Object { Write-Error $_.Message }; exit 1 }"
            )
            result = subprocess.run(
                [powershell, "-NoProfile", "-NonInteractive", "-Command", command],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(0, result.returncode, f"{relative_path}: {result.stderr or result.stdout}")


if __name__ == "__main__":
    unittest.main()
