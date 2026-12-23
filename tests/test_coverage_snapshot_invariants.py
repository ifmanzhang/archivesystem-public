from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from backend.app.consistency_service import count_consistency_report
from backend.app.infrastructure.sqlite.database import connect_database, init_schema
from backend.app.maintenance.coverage import mark_coverage_snapshots_stale, update_coverage_snapshot


class CoverageSnapshotInvariantTest(unittest.TestCase):
    def test_stale_invalidation_clears_verified_counts_and_is_visible_to_consistency_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            conn = connect_database(Path(tmp) / "archive.db")
            try:
                init_schema(conn)
                conn.execute(
                    """
                    INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path)
                    VALUES ('root-1', 'Root', 'C:/Root', 'C:/Root/.archive')
                    """
                )
                conn.execute(
                    """
                    INSERT INTO assets(
                      asset_id, root_id, relative_path, absolute_path_hash, size_bytes,
                      mtime_ns, file_format, media_type, content_signature
                    )
                    VALUES ('asset-1', 'root-1', 'Day1/a.jpg', 'hash', 10, 1, 'jpg', 'image', 'sig')
                    """
                )
                update_coverage_snapshot(
                    conn,
                    root_id="root-1",
                    folder_path="Day1",
                    media_types=["image"],
                    model_id="model",
                    qdrant_collection="collection",
                    total_count=1,
                    thumbnail_fast=1,
                    thumbnail_verified=1,
                    embedding_fast=0,
                    embedding_verified=0,
                    verified_at="2026-01-01 00:00:00",
                )
                conn.commit()

                mark_coverage_snapshots_stale(
                    conn,
                    root_id="root-1",
                    folder_path="Day1",
                    reason="test:mutation",
                )
                conn.commit()

                snapshot = conn.execute("SELECT stale_reason, thumbnail_verified, embedding_verified FROM coverage_snapshots").fetchone()
                report = count_consistency_report(
                    conn,
                    root_id="root-1",
                    folder_path="Day1",
                    model_id="model",
                    qdrant_collection="collection",
                )
            finally:
                conn.close()

        self.assertEqual("test:mutation", snapshot["stale_reason"])
        self.assertIsNone(snapshot["thumbnail_verified"])
        self.assertIsNone(snapshot["embedding_verified"])
        self.assertEqual(1, report["asset_listing_total"])
        self.assertEqual(1, report["folder_tree_total"])
        self.assertIn("test:mutation", report["stale_reasons"])


if __name__ == "__main__":
    unittest.main()
