from __future__ import annotations

import math
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from backend.app.domains.assets.image_cluster_features import (
    TEMPORARY_VISUAL_FEATURE_IDS,
    build_temporary_image_cluster_features,
    temporary_feature_counts,
)
from backend.app.domains.assets.image_clusters import ImageClusterScopeRequest, image_cluster_feature_availability
from backend.app.domains.assets.image_cluster_query_batches import IMAGE_CLUSTER_QUERY_BATCH_SIZE
from tests.test_image_clusters import add_asset, make_conn


def _asset(conn, asset_id: str) -> dict:
    row = conn.execute("SELECT * FROM assets WHERE asset_id=?", (asset_id,)).fetchone()
    return dict(row)


def _write_image(path: Path, color: tuple[int, int, int] = (64, 128, 192)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (80, 60), color=color)
    image.save(path, format="JPEG")


class ImageClusterTemporaryFeatureTests(unittest.TestCase):
    def test_preview_artifact_metadata_is_prefetched_in_batches(self) -> None:
        asset_count = IMAGE_CLUSTER_QUERY_BATCH_SIZE * 2 + 3
        with tempfile.TemporaryDirectory() as temp:
            conn = make_conn()
            try:
                for index in range(asset_count):
                    add_asset(
                        conn,
                        f"asset-{index:04d}",
                        file_format="dng",
                        current_embedding=False,
                    )
                conn.commit()
                assets = [dict(row) for row in conn.execute("SELECT * FROM assets ORDER BY asset_id").fetchall()]
                statements: list[str] = []
                conn.set_trace_callback(statements.append)

                features = build_temporary_image_cluster_features(
                    conn,
                    assets,
                    derived_dir=Path(temp) / "derived",
                )
                conn.set_trace_callback(None)

                artifact_selects = [statement for statement in statements if "FROM derived_artifacts" in statement]
                self.assertEqual(asset_count, len(features))
                self.assertEqual(
                    math.ceil(asset_count / IMAGE_CLUSTER_QUERY_BATCH_SIZE),
                    len(artifact_selects),
                )
            finally:
                conn.set_trace_callback(None)
                conn.close()

    def test_registered_preview_is_used_for_temporary_visual_features(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root_dir = base / "root"
            derived_dir = base / "derived"
            preview_path = derived_dir / "previews" / "asset-a.jpg"
            _write_image(preview_path)
            conn = make_conn()
            try:
                conn.execute("UPDATE library_roots SET root_path=? WHERE root_id='root-1'", (str(root_dir),))
                add_asset(conn, "asset-a", relative_path="raw/asset-a.dng", file_format="dng")
                conn.execute(
                    """
                    INSERT INTO derived_artifacts(
                      artifact_id, asset_id, artifact_type, relative_path, artifact_path, size_bytes
                    )
                    VALUES ('artifact-a', 'asset-a', 'full_preview', 'previews/asset-a.jpg', 'previews/asset-a.jpg', 10)
                    """
                )
                before_count = conn.execute("SELECT COUNT(*) FROM derived_artifacts").fetchone()[0]

                features = build_temporary_image_cluster_features(
                    conn,
                    [_asset(conn, "asset-a")],
                    derived_dir=derived_dir,
                )

                self.assertEqual("preview", features["asset-a"]["source"])
                self.assertEqual(16, len(features["asset-a"]["features"]["near_duplicate_hash"]))
                for feature_id in TEMPORARY_VISUAL_FEATURE_IDS:
                    if feature_id != "exif_time_device":
                        self.assertIn(feature_id, features["asset-a"]["features"])
                self.assertEqual(before_count, conn.execute("SELECT COUNT(*) FROM derived_artifacts").fetchone()[0])
            finally:
                conn.close()

    def test_jpeg_source_fallback_is_allowed_when_preview_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root_dir = base / "root"
            source_path = root_dir / "asset-b.jpg"
            _write_image(source_path, color=(220, 80, 40))
            conn = make_conn()
            try:
                conn.execute("UPDATE library_roots SET root_path=? WHERE root_id='root-1'", (str(root_dir),))
                add_asset(conn, "asset-b", relative_path="asset-b.jpg", file_format="jpg")

                features = build_temporary_image_cluster_features(
                    conn,
                    [_asset(conn, "asset-b")],
                    derived_dir=base / "derived",
                )

                self.assertEqual("source", features["asset-b"]["source"])
                self.assertIn("color", features["asset-b"]["features"])
                self.assertIn("texture", features["asset-b"]["features"])
            finally:
                conn.close()

    def test_raw_source_is_not_read_without_registered_preview(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root_dir = base / "root"
            raw_path = root_dir / "asset-c.dng"
            raw_path.parent.mkdir(parents=True, exist_ok=True)
            raw_path.write_bytes(b"not a preview image")
            conn = make_conn()
            try:
                conn.execute("UPDATE library_roots SET root_path=? WHERE root_id='root-1'", (str(root_dir),))
                add_asset(conn, "asset-c", relative_path="asset-c.dng", file_format="dng")

                features = build_temporary_image_cluster_features(
                    conn,
                    [_asset(conn, "asset-c")],
                    derived_dir=base / "derived",
                )

                self.assertEqual("none", features["asset-c"]["source"])
                self.assertNotIn("image_error", features["asset-c"])
                self.assertIn("color", features["asset-c"]["missing_features"])
                self.assertIn("near_duplicate_hash", features["asset-c"]["missing_features"])
            finally:
                conn.close()

    def test_feature_counts_feed_availability_without_long_term_storage(self) -> None:
        feature_sets = {
            "a": {"features": {"color": [1.0], "texture": [1.0]}},
            "b": {"features": {"color": [0.5]}},
        }

        counts = temporary_feature_counts(feature_sets)
        availability = image_cluster_feature_availability(
            ImageClusterScopeRequest(root_id="root-1"),
            vector_feature_counts=counts,
            total_images=3,
        )
        by_feature = {item["feature_id"]: item for item in availability}

        self.assertEqual(2, by_feature["color"]["available_images"])
        self.assertEqual(1, by_feature["color"]["missing_images"])
        self.assertTrue(by_feature["color"]["available"])
        self.assertEqual(1, by_feature["texture"]["available_images"])
        self.assertIn("临时特征", by_feature["color"]["reason"])


if __name__ == "__main__":
    unittest.main()
