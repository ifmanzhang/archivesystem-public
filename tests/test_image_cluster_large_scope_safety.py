from __future__ import annotations

from contextlib import ExitStack
import math
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from backend.app.domains.assets import image_clusters as image_clusters_module
from backend.app.domains.assets.image_cluster_service import _retrieve_projected_feature_vectors
from backend.app.domains.assets.image_cluster_scope import ImageClusterScopeRequest
from backend.app.domains.assets.image_cluster_service_run import image_cluster_compute_progress_base
from backend.app.domains.assets.image_clusters import build_image_cluster_result
from backend.app.infrastructure.vector_store import VectorRecord


class ImageClusterLargeScopeSafetyTests(unittest.TestCase):
    def test_progress_uses_scope_size_for_the_exact_safety_boundary(self) -> None:
        progress = image_cluster_compute_progress_base(
            ImageClusterScopeRequest(root_id="root-1"),
            SimpleNamespace(
                assets=[{"asset_id": f"asset-{index}"} for index in range(17)],
                scope_hash="scope-large",
                scope_label="Large scope",
            ),
            feature_counts={"openclip": 2},
            vector_records=[],
            vector_count=2,
            exact_limit=16,
            dinov2_enabled=False,
        )

        self.assertEqual("approx", progress["algorithm_mode"])
        self.assertEqual(2, progress["vector_images"])

    def test_large_scope_vector_retrieval_projects_and_releases_each_256_record_batch(self) -> None:
        class RecordingStore:
            def __init__(self) -> None:
                self.calls: list[list[str]] = []
                self.vector = [float(index % 17) for index in range(1280)]

            def retrieve_vectors(self, _collection: str, embedding_ids: list[str]) -> list[VectorRecord]:
                self.calls.append(list(embedding_ids))
                return [VectorRecord(embedding_id, self.vector, {"asset_id": embedding_id}) for embedding_id in embedding_ids]

        size = 513
        rows = [
            {"asset_id": f"asset-{index}", "embedding_id": f"embedding-{index}", "vector_dim": 1280}
            for index in range(size)
        ]
        store = RecordingStore()

        vectors, warnings = _retrieve_projected_feature_vectors(store, "vectors", rows, feature_id="openclip")

        self.assertEqual([], warnings)
        self.assertEqual([256, 256, 1], [len(call) for call in store.calls])
        self.assertEqual(size, len(vectors))
        self.assertTrue(all(isinstance(vector, np.ndarray) for vector in vectors.values()))
        self.assertTrue(all(vector.shape == (24,) and vector.dtype == np.float32 for vector in vectors.values()))

    def test_full_policy_uses_a_larger_but_still_bounded_landmark_profile(self) -> None:
        size = 65
        assets, embedding_rows, vector_records = _cluster_inputs(size)
        layout_sizes: list[int] = []
        full_progress: list[dict[str, object]] = []

        def fake_layout(similarity: np.ndarray):
            layout_sizes.append(len(similarity))
            coordinates = _test_coordinates(len(similarity))
            return [tuple(float(value) for value in row) for row in coordinates], "profile_test", []

        with patch.object(image_clusters_module, "_layout_coordinates", side_effect=fake_layout):
            degraded = build_image_cluster_result(
                job_id="large-degraded",
                request=ImageClusterScopeRequest(root_id="root-1", large_scope_policy="degraded"),
                assets=assets,
                embedding_rows=embedding_rows,
                vector_records=vector_records,
                model_id="test-model",
                qdrant_collection="test-vectors",
                generated_at="2026-07-11 12:00:00",
                exact_limit=16,
            )
            full = build_image_cluster_result(
                job_id="large-full",
                request=ImageClusterScopeRequest(root_id="root-1", large_scope_policy="full"),
                assets=assets,
                embedding_rows=embedding_rows,
                vector_records=vector_records,
                model_id="test-model",
                qdrant_collection="test-vectors",
                generated_at="2026-07-11 12:00:00",
                exact_limit=16,
                progress_callback=lambda _phase, _processed, _total, extra: full_progress.append(extra),
            )

        self.assertEqual(2, len(layout_sizes))
        self.assertLess(layout_sizes[0], layout_sizes[1])
        self.assertLess(layout_sizes[1], size)
        self.assertTrue(any("landmark 上限 256" in warning for warning in degraded["warnings"]))
        self.assertTrue(any("高精度分块" in warning and "landmark 上限 512" in warning for warning in full["warnings"]))
        self.assertTrue(
            any(
                extra.get("large_scope_policy") == "full"
                and extra.get("approximation_profile") == "high_precision_blocked"
                and extra.get("landmark_limit") == 512
                for extra in full_progress
            )
        )

    def test_large_scope_never_builds_full_pairwise_matrix_and_layout_only_sees_landmarks(self) -> None:
        size = 41
        exact_limit = 16
        assets, embedding_rows, vector_records = _cluster_inputs(size)
        progress: list[tuple[str, int, int, dict[str, object]]] = []
        layout_shapes: list[tuple[int, int]] = []

        def fake_umap(distance: np.ndarray) -> tuple[np.ndarray, list[str]]:
            layout_shapes.append(tuple(distance.shape))
            return _test_coordinates(len(distance)), []

        with ExitStack() as stack:
            _guard_full_matrix_allocations(stack, forbidden_size=size)
            stack.enter_context(
                patch.object(
                    image_clusters_module,
                    "_weighted_similarity_items",
                    side_effect=AssertionError("large scope entered the dense exact similarity path"),
                )
            )
            stack.enter_context(patch.object(image_clusters_module, "_umap_coordinates_subprocess", side_effect=fake_umap))
            first = build_image_cluster_result(
                job_id="large-1",
                request=ImageClusterScopeRequest(root_id="root-1"),
                assets=assets,
                embedding_rows=embedding_rows,
                vector_records=vector_records,
                model_id="test-model",
                qdrant_collection="test-vectors",
                generated_at="2026-07-11 12:00:00",
                exact_limit=exact_limit,
                progress_callback=lambda phase, processed, total, extra: progress.append((phase, processed, total, extra)),
            )
            second = build_image_cluster_result(
                job_id="large-2",
                request=ImageClusterScopeRequest(root_id="root-1"),
                assets=assets,
                embedding_rows=embedding_rows,
                vector_records=vector_records,
                model_id="test-model",
                qdrant_collection="test-vectors",
                generated_at="2026-07-11 12:00:00",
                exact_limit=exact_limit,
            )

        self.assertEqual("approx", first["algorithm_mode"])
        self.assertEqual(size, first["vector_images"])
        self.assertEqual(size, len(first["map_nodes"]))
        self.assertEqual(first["clusters"], second["clusters"])
        self.assertEqual(first["singletons"], second["singletons"])
        self.assertEqual(first["map_nodes"], second["map_nodes"])
        self.assertTrue(layout_shapes)
        self.assertTrue(all(rows == columns and rows < size for rows, columns in layout_shapes))
        self.assertTrue(any("N×N" in warning and str(exact_limit) in warning for warning in first["warnings"]))
        self.assertTrue(any("landmark" in warning for warning in first["warnings"]))
        self.assertTrue(
            any(
                phase == "clustering_approx"
                and extra.get("exact_limit") == exact_limit
                and 0 < int(extra.get("landmark_count") or 0) < size
                for phase, _processed, _total, extra in progress
            )
        )
        self.assertTrue(any(phase == "map_layout" and processed == total == size for phase, processed, total, _extra in progress))
        self.assertTrue(
            all(
                math.isfinite(float(node[axis])) and 0.0 <= float(node[axis]) <= 1.0
                for node in first["map_nodes"]
                for axis in ("x", "y", "z")
            )
        )

    def test_large_scope_mds_fallback_receives_only_landmark_distance_matrix(self) -> None:
        size = 37
        assets, embedding_rows, vector_records = _cluster_inputs(size)
        mds_shapes: list[tuple[int, int]] = []

        def fake_mds(distance: np.ndarray) -> np.ndarray:
            mds_shapes.append(tuple(distance.shape))
            return _test_coordinates(len(distance))

        with patch.object(image_clusters_module, "_weighted_similarity_items", side_effect=AssertionError("dense path used")):
            with patch.object(image_clusters_module, "_umap_coordinates_subprocess", side_effect=RuntimeError("disabled for test")):
                with patch.object(image_clusters_module, "_classical_mds_coordinates", side_effect=fake_mds):
                    result = build_image_cluster_result(
                        job_id="large-mds",
                        request=ImageClusterScopeRequest(root_id="root-1"),
                        assets=assets,
                        embedding_rows=embedding_rows,
                        vector_records=vector_records,
                        model_id="test-model",
                        qdrant_collection="test-vectors",
                        generated_at="2026-07-11 12:00:00",
                        exact_limit=12,
                    )

        self.assertEqual("approx", result["algorithm_mode"])
        self.assertEqual("landmark_classical_mds_fallback", result["map_layout"]["method"])
        self.assertTrue(mds_shapes)
        self.assertTrue(all(rows == columns and rows < size for rows, columns in mds_shapes))

    def test_scope_at_threshold_keeps_the_existing_exact_pipeline(self) -> None:
        size = 4
        assets, embedding_rows, vector_records = _cluster_inputs(size)

        with patch.object(
            image_clusters_module,
            "build_large_scope_cluster_result",
            side_effect=AssertionError("small exact scope entered the degraded path"),
        ):
            result = build_image_cluster_result(
                job_id="small-exact",
                request=ImageClusterScopeRequest(root_id="root-1"),
                assets=assets,
                embedding_rows=embedding_rows,
                vector_records=vector_records,
                model_id="test-model",
                qdrant_collection="test-vectors",
                generated_at="2026-07-11 12:00:00",
                exact_limit=size,
            )

        self.assertEqual("exact", result["algorithm_mode"])
        self.assertFalse(any("N×N" in warning for warning in result["warnings"]))


def _cluster_inputs(size: int) -> tuple[list[dict[str, str]], list[dict[str, str]], list[VectorRecord]]:
    assets: list[dict[str, str]] = []
    embedding_rows: list[dict[str, str]] = []
    records: list[VectorRecord] = []
    for index in range(size):
        asset_id = f"asset-{index:04d}"
        embedding_id = f"embedding-{index:04d}"
        assets.append({"asset_id": asset_id, "content_signature": f"signature-{index:04d}"})
        embedding_rows.append({"asset_id": asset_id, "embedding_id": embedding_id})
        if index < size // 2:
            vector = [1.0, 0.02 * (index % 5), 0.0, 0.01]
        else:
            vector = [0.0, 1.0, 0.02 * (index % 5), 0.01]
        records.append(VectorRecord(embedding_id=embedding_id, vector=vector, payload={"asset_id": asset_id}))
    return assets, embedding_rows, records


def _test_coordinates(size: int) -> np.ndarray:
    if size <= 0:
        return np.zeros((0, 3), dtype=np.float32)
    index = np.arange(size, dtype=np.float32)
    denominator = float(max(1, size - 1))
    return np.column_stack((index / denominator, (index % 5) / 4.0, (index % 7) / 6.0)).astype(np.float32)


def _guard_full_matrix_allocations(stack: ExitStack, *, forbidden_size: int) -> None:
    for name in ("zeros", "empty", "ones", "full"):
        original = getattr(np, name)

        def guarded(shape, *args, _original=original, **kwargs):
            if _shape_tuple(shape) == (forbidden_size, forbidden_size):
                raise AssertionError(f"attempted full {forbidden_size}x{forbidden_size} allocation")
            return _original(shape, *args, **kwargs)

        stack.enter_context(patch.object(np, name, side_effect=guarded))


def _shape_tuple(shape: object) -> tuple[int, ...] | None:
    if isinstance(shape, int):
        return (shape,)
    if isinstance(shape, (tuple, list)):
        try:
            return tuple(int(value) for value in shape)
        except (TypeError, ValueError):
            return None
    return None


if __name__ == "__main__":
    unittest.main()
