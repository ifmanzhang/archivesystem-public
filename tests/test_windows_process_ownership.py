from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = shutil.which("powershell")


@unittest.skipUnless(os.name == "nt" and POWERSHELL, "Windows PowerShell is required")
class WindowsProcessOwnershipScriptTest(unittest.TestCase):
    def test_verified_owned_orphan_can_be_stopped_before_it_starts_listening(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            helper = REPO_ROOT / "scripts" / "windows" / "process_ownership.ps1"
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
            owner = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
            try:
                write_command = (
                    f". {self._powershell_literal(helper)}; "
                    f"Write-OwnedProcessRecord -RepoRoot {self._powershell_literal(temporary_root)} "
                    f"-Role vite -ProcessId {child.pid} -OwnerProcessId {owner.pid} | Out-Null"
                )
                written = subprocess.run(
                    [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", write_command],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=15,
                    check=False,
                )
                self.assertEqual(0, written.returncode, written.stderr)

                owner.kill()
                owner.wait(timeout=5)
                report = self._cleanup_vite(
                    helper=helper,
                    root=temporary_root,
                    port=self._unused_loopback_port(),
                )

                self.assertTrue(report["Terminated"])
                self.assertIn("before it acquired port", report["Message"])
                child.wait(timeout=5)
                self.assertFalse((temporary_root / "archive_data" / "run" / "vite.pid").exists())
            finally:
                if owner.poll() is None:
                    owner.kill()
                owner.wait(timeout=5)
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=5)

    def test_wildcard_listener_is_reported_as_a_loopback_port_conflict(self) -> None:
        helper = REPO_ROOT / "scripts" / "windows" / "process_ownership.ps1"
        listener = subprocess.Popen(
            [
                sys.executable,
                "-c",
                (
                    "import socket,time; "
                    "server=socket.socket(); "
                    "server.bind(('0.0.0.0',0)); "
                    "server.listen(); "
                    "print(server.getsockname()[1],flush=True); "
                    "time.sleep(30)"
                ),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        try:
            assert listener.stdout is not None
            port_line = listener.stdout.readline().strip()
            self.assertTrue(port_line, "wildcard listener did not report its port")
            command = (
                f". {self._powershell_literal(helper)}; "
                f"$ids = @(Get-LoopbackListeningProcessIds -Port {int(port_line)}); "
                "[pscustomobject]@{ ids = $ids } | ConvertTo-Json -Compress"
            )
            completed = subprocess.run(
                [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=15,
                check=False,
            )
            self.assertEqual(0, completed.returncode, completed.stderr)
            detected = json.loads(completed.stdout.strip().splitlines()[-1])["ids"]
            detected_ids = detected if isinstance(detected, list) else [detected]
            self.assertIn(listener.pid, detected_ids)
        finally:
            if listener.poll() is None:
                listener.kill()
            listener.wait(timeout=5)
            if listener.stdout is not None:
                listener.stdout.close()
            if listener.stderr is not None:
                listener.stderr.close()

    def test_vite_listener_requires_a_dead_recorded_owner_before_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            helper = REPO_ROOT / "scripts" / "windows" / "process_ownership.ps1"
            listener = subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    (
                        "import socket,time; "
                        "server=socket.socket(); "
                        "server.bind(('127.0.0.1',0)); "
                        "server.listen(); "
                        "print(server.getsockname()[1],flush=True); "
                        "time.sleep(30)"
                    ),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
            )
            owner = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
            try:
                assert listener.stdout is not None
                port_line = listener.stdout.readline().strip()
                self.assertTrue(port_line, "dummy listener did not report its port")
                port = int(port_line)
                record_path = temporary_root / "archive_data" / "run" / "vite.pid"
                write_command = (
                    f". {self._powershell_literal(helper)}; "
                    f"Write-OwnedProcessRecord -RepoRoot {self._powershell_literal(temporary_root)} "
                    f"-Role vite -ProcessId {listener.pid} -OwnerProcessId {owner.pid} | Out-Null"
                )
                written = subprocess.run(
                    [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", write_command],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=15,
                    check=False,
                )
                self.assertEqual(0, written.returncode, written.stderr)
                self.assertTrue(record_path.exists())

                competing_command = (
                    f". {self._powershell_literal(helper)}; "
                    f"Write-OwnedProcessRecord -RepoRoot {self._powershell_literal(temporary_root)} "
                    f"-Role vite -ProcessId {owner.pid} -OwnerProcessId {listener.pid} | Out-Null"
                )
                competing = subprocess.run(
                    [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", competing_command],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=15,
                    check=False,
                )
                self.assertNotEqual(0, competing.returncode, "a concurrent claim replaced vite.pid")
                persisted = json.loads(record_path.read_text(encoding="utf-8"))
                self.assertEqual(listener.pid, persisted["process"]["pid"])

                active_owner_report = self._cleanup_vite(
                    helper=helper,
                    root=temporary_root,
                    port=port,
                )
                self.assertFalse(active_owner_report["Terminated"])
                self.assertIn("owner is still running", active_owner_report["Message"])
                self.assertIsNone(listener.poll())
                self.assertTrue(record_path.exists())

                owner.kill()
                owner.wait(timeout=5)
                orphan_report = self._cleanup_vite(
                    helper=helper,
                    root=temporary_root,
                    port=port,
                )
                self.assertTrue(orphan_report["Terminated"])
                listener.wait(timeout=5)
                self.assertFalse(record_path.exists())
            finally:
                if owner.poll() is None:
                    owner.kill()
                owner.wait(timeout=5)
                if listener.poll() is None:
                    listener.kill()
                listener.wait(timeout=5)
                if listener.stdout is not None:
                    listener.stdout.close()
                if listener.stderr is not None:
                    listener.stderr.close()

    def test_malformed_valid_json_records_never_terminate_untracked_listener(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            script_directory = temporary_root / "scripts" / "windows"
            run_directory = temporary_root / "archive_data" / "run"
            script_directory.mkdir(parents=True)
            run_directory.mkdir(parents=True)
            stop_script = script_directory / "stop.ps1"
            shutil.copy2(REPO_ROOT / "scripts" / "windows" / "stop.ps1", stop_script)

            dummy = subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    (
                        "import socket,time; "
                        "listener=socket.socket(); "
                        "listener.bind(('127.0.0.1',0)); "
                        "listener.listen(); "
                        "print(listener.getsockname()[1],flush=True); "
                        "time.sleep(30)"
                    ),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
            )
            try:
                assert dummy.stdout is not None
                port_line = dummy.stdout.readline().strip()
                self.assertTrue(port_line, "dummy listener did not report its port")
                backend_port = int(port_line)
                qdrant_port = self._unused_loopback_port()
                malformed_processes = [
                    {
                        "pid": f"{dummy.pid}x",
                        "executable": sys.executable,
                        "creation_time_100ns": 1,
                    },
                    {
                        "pid": dummy.pid,
                        "executable": sys.executable,
                        "creation_time_100ns": -1,
                    },
                    {
                        "pid": dummy.pid,
                        "executable": "\0",
                        "creation_time_100ns": 1,
                    },
                ]
                for process_record in malformed_processes:
                    with self.subTest(process_record=process_record):
                        record_path = run_directory / "backend.pid"
                        record_path.write_text(
                            json.dumps(
                                {
                                    "version": 1,
                                    "role": "backend",
                                    "process": process_record,
                                    "owner": None,
                                }
                            ),
                            encoding="utf-8",
                        )
                        completed = subprocess.run(
                            [
                                POWERSHELL,
                                "-NoProfile",
                                "-NonInteractive",
                                "-File",
                                str(stop_script),
                                "-BackendPort",
                                str(backend_port),
                                "-QdrantPort",
                                str(qdrant_port),
                            ],
                            capture_output=True,
                            text=True,
                            encoding="utf-8",
                            timeout=15,
                            check=False,
                        )
                        self.assertEqual(completed.returncode, 0, completed.stderr)
                        self.assertIsNone(dummy.poll(), "malformed record terminated dummy listener")
                        self.assertTrue(record_path.exists(), "invalid ownership record must be retained")
                        self.assertIn(
                            "invalid ownership fingerprint",
                            completed.stdout + completed.stderr,
                        )
            finally:
                if dummy.poll() is None:
                    dummy.kill()
                dummy.wait(timeout=5)
                if dummy.stdout is not None:
                    dummy.stdout.close()
                if dummy.stderr is not None:
                    dummy.stderr.close()

    @staticmethod
    def _unused_loopback_port() -> int:
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            return int(listener.getsockname()[1])

    @staticmethod
    def _powershell_literal(value: Path) -> str:
        return "'" + str(value).replace("'", "''") + "'"

    def _cleanup_vite(self, *, helper: Path, root: Path, port: int) -> dict[str, object]:
        cleanup_command = (
            f". {self._powershell_literal(helper)}; "
            f"$report = Stop-VerifiedOwnedOrphanPortProcess "
            f"-RepoRoot {self._powershell_literal(root)} -Role vite -Port {port}; "
            "$report | ConvertTo-Json -Compress"
        )
        completed = subprocess.run(
            [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", cleanup_command],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15,
            check=False,
        )
        self.assertEqual(0, completed.returncode, completed.stderr)
        return json.loads(completed.stdout.strip().splitlines()[-1])


if __name__ == "__main__":
    unittest.main()
