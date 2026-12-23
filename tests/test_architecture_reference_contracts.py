from __future__ import annotations

from pathlib import Path
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]
REFERENCE = REPO_ROOT / "ARCHITECTURE_REFERENCE.md"


class ArchitectureReferenceContractsTest(unittest.TestCase):
    def _reference_text(self) -> str:
        return REFERENCE.read_text(encoding="utf-8-sig")

    def test_reference_document_exists_and_is_utf8_text(self) -> None:
        self.assertTrue(REFERENCE.exists(), "ARCHITECTURE_REFERENCE.md must exist at the repository root")
        text = self._reference_text()
        self.assertIn("# ArchiveSystem \u67b6\u6784\u5b9a\u4f4d\u53c2\u8003", text)
        self.assertNotIn("\ufffd", text)
        for marker in ("\u93c4", "\u9422", "\u951b", "\u7a0b\ufffd", "\u4e5c"):
            self.assertNotIn(marker, text)

    def test_reference_document_has_required_sections(self) -> None:
        text = self._reference_text()
        required_sections = [
            "## \u7ef4\u62a4\u89c4\u5219",
            "## \u5feb\u901f\u5b9a\u4f4d\u6307\u5357",
            "## \u7cfb\u7edf\u603b\u89c8",
            "## \u76ee\u5f55\u804c\u8d23\u5730\u56fe",
            "## \u524d\u540e\u7aef\u8c03\u7528\u7d22\u5f15",
            "## \u52a0\u5de5\u6d41\u7a0b\u7d22\u5f15",
            "## \u6570\u636e\u5e93\u7ed3\u6784\u7d22\u5f15",
            "## Tauri command \u7d22\u5f15",
            "## \u6d4b\u8bd5\u4e0e\u62a4\u680f\u7d22\u5f15",
            "## \u5e38\u89c1\u5b9a\u4f4d\u8def\u5f84",
            "## \u4fee\u6539\u65f6\u5fc5\u987b\u540c\u6b65\u672c\u6587\u6863\u7684\u89e6\u53d1\u5668",
        ]
        for section in required_sections:
            self.assertIn(section, text)

    def test_reference_mentions_core_architecture_targets(self) -> None:
        text = self._reference_text()
        required_terms = [
            "backend/app/core",
            "backend/app/domains",
            "backend/app/infrastructure",
            "backend/app/maintenance",
            "backend/app/routes",
            "frontend/src/api",
            "frontend/src/workspace",
            "frontend/src/components",
            "src-tauri/src/service_runtime",
            "src-tauri/src/native_player",
        ]
        for term in required_terms:
            self.assertIn(term, text)

    def test_reference_mentions_key_interfaces_and_workflows(self) -> None:
        text = self._reference_text()
        required_terms = [
            "assetsApi",
            "jobsApi",
            "rootsApi",
            "storageApi",
            "searchApi",
            "copyApi",
            "videoApi",
            "systemApi",
            "/api/assets",
            "/api/thumbnails/backfill",
            "/api/jobs/events",
            "/api/videos/process",
            "/api/storage/cleanup/execute",
            "native_player_open",
            "native_player_set_lut",
        ]
        for term in required_terms:
            self.assertIn(term, text)

    def test_reference_mentions_key_database_structures(self) -> None:
        text = self._reference_text()
        required_terms = [
            "schema_migrations",
            "library_roots",
            "assets",
            "asset_folders",
            "folder_facets",
            "jobs",
            "job_items",
            "job_events",
            "job_retry_plans",
            "derived_artifacts",
            "coverage_snapshots",
            "segments",
            "embeddings",
            "relink_candidates",
            "Qdrant",
        ]
        for term in required_terms:
            self.assertIn(term, text)

    def test_reference_contract_is_static_only(self) -> None:
        test_text = Path(__file__).read_text(encoding="utf-8")
        forbidden_patterns = [
            "from backend.app." + "main import",
            "Test" + "Client(",
            "uvi" + "corn.run",
            "sub" + "process.",
            "req" + "uests.",
            "ht" + "tpx.",
            "connect_" + "database(",
            "init_" + "schema(",
            "start_" + "services(",
        ]
        for pattern in forbidden_patterns:
            self.assertNotIn(pattern, test_text)


if __name__ == "__main__":
    unittest.main()
