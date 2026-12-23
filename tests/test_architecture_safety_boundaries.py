from __future__ import annotations

from pathlib import Path
import re
import unittest
from urllib.parse import urlparse


REPO_ROOT = Path(__file__).resolve().parents[1]
E2E_ROOT = REPO_ROOT / "frontend" / "e2e"

LOCAL_DATA_MARKERS = (
    "archive_data/",
    "local_roots/",
    "models/",
    "snapshots/",
)
ABSOLUTE_URL = re.compile(r"https?://[^\s\"'`<>]+")


class SafetyBoundaryTest(unittest.TestCase):
    def test_real_data_directories_remain_ignored(self) -> None:
        entries = {
            line.strip() for line in (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines() if line.strip() and not line.lstrip().startswith("#")
        }
        self.assertTrue(set(LOCAL_DATA_MARKERS).issubset(entries))
        self.assertIn(".test_tmp/", entries)

    def test_browser_tests_cannot_target_external_hosts_or_real_data_paths(self) -> None:
        offenders: list[str] = []
        for path in sorted(E2E_ROOT.rglob("*.ts")):
            text = path.read_text(encoding="utf-8")
            for marker in LOCAL_DATA_MARKERS:
                if marker in text or marker.replace("/", "\\") in text:
                    offenders.append(f"{path.relative_to(REPO_ROOT).as_posix()}: real-data marker {marker}")
            for url in ABSOLUTE_URL.findall(text):
                hostname = urlparse(url).hostname
                if hostname not in {"127.0.0.1", "localhost", "www.w3.org"}:
                    offenders.append(f"{path.relative_to(REPO_ROOT).as_posix()}: external URL {url}")

        self.assertEqual([], offenders)

    def test_every_browser_spec_uses_the_unmocked_api_network_guard(self) -> None:
        missing_guard = [
            path.relative_to(REPO_ROOT).as_posix()
            for path in sorted(E2E_ROOT.glob("*.spec.ts"))
            if 'from "./fixtures/safeTest"' not in path.read_text(encoding="utf-8")
        ]

        self.assertEqual([], missing_guard)

        playwright_config = (REPO_ROOT / "frontend" / "playwright.config.ts").read_text(encoding="utf-8")
        vite_config = (REPO_ROOT / "frontend" / "vite.config.ts").read_text(encoding="utf-8")
        self.assertIn('baseURL: "http://127.0.0.1:5174"', playwright_config)
        self.assertIn("--mode e2e", playwright_config)
        self.assertIn("reuseExistingServer: false", playwright_config)
        self.assertIn('mode === "e2e" ? 5174 : 5173', vite_config)
        self.assertIn('mode === "e2e"', vite_config)


if __name__ == "__main__":
    unittest.main()
