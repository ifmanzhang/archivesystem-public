from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from backend.app.core.config import Settings
from backend.app.domains.assets.image_cluster_service import ImageClusterApiService
from backend.app.domains.assets import image_cluster_service_run as cluster_run_module
from backend.app.domains.assets.image_cluster_service_run import publish_image_cluster_result
from backend.app.domains.assets.image_cluster_repository import create_run_from_result, record_group_decision
from backend.app.domains.assets import image_clusters as image_clusters_module
from backend.app.domains.assets.image_clusters import (
    ImageClusterScopeRequest,
    build_image_cluster_result,
    collect_active_image_embeddings,
    collect_image_cluster_scope,
    image_cluster_result_path,
    image_cluster_feature_availability,
    image_cluster_scope_hash,
    image_cluster_scope_label,
    read_image_cluster_result,
    write_image_cluster_result,
)
from backend.app.domains.assets.saved_views import create_saved_view, ensure_saved_views_schema
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.infrastructure.sqlite.schema import SCHEMA
from backend.app.infrastructure.vector_store import InMemoryVectorStore


MODEL_ID = "model-test"
QDRANT_COLLECTION = "collection-test"


def make_conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    ensure_saved_views_schema(conn)
    conn.execute(
        """
        INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path, status)
        VALUES ('root-1', 'Root', '/library', '/sidecar', 'active')
        """
    )
    return conn


def _minimal_publish_result(job_id: str, *, publisher: str) -> dict:
    return {
        "job_id": job_id,
        "root_id": "root-1",
        "generated_at": "2026-07-10T00:00:00+00:00",
        "scope_hash": "scope",
        "scope_label": "Root",
        "tightness": "standard",
        "similarity_profile": {"preset": "balanced_visual", "weights": {}},
        "clusters": [],
        "singletons": [],
        "total_images": 0,
        "publisher": publisher,
    }


def add_asset(
    conn,
    asset_id: str,
    *,
    relative_path: str | None = None,
    media_type: str = "image",
    file_format: str = "jpg",
    file_status: str = "online",
    current_embedding: bool = True,
) -> None:
    relative_path = relative_path or f"{asset_id}.{file_format}"
    conn.execute(
        """
        INSERT INTO assets(
          asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
          file_format, media_type, scan_status, file_status, content_signature
        )
        VALUES (?, 'root-1', ?, ?, 100, 1, ?, ?, 'indexed', ?, ?)
        """,
        (asset_id, relative_path, f"hash-{asset_id}", file_format, media_type, file_status, f"sig-{asset_id}"),
    )
    if current_embedding and media_type == "image":
        conn.execute(
            """
            INSERT INTO segments(segment_id, asset_id, segment_type, locator_json)
            VALUES (?, ?, 'image_primary', '{"role":"primary"}')
            """,
            (f"seg-{asset_id}", asset_id),
        )
        conn.execute(
            """
            INSERT INTO embeddings(
              embedding_id, asset_id, segment_id, model_id, qdrant_collection,
              status, vector_dim, content_signature
            )
            VALUES (?, ?, ?, ?, ?, 'active', 32, ?)
            """,
            (f"embed-{asset_id}", asset_id, f"seg-{asset_id}", MODEL_ID, QDRANT_COLLECTION, f"sig-{asset_id}"),
        )


def persisted_cluster_result(job_id: str, *, generated_at: str = "2026-05-31T12:00:00+00:00") -> dict:
    return {
        "version": 1,
        "job_id": job_id,
        "generated_at": generated_at,
        "scope_hash": "scope-stable",
        "scope_label": "Root",
        "root_id": "root-1",
        "folder_path": "",
        "tightness": "standard",
        "similarity_profile": {
            "preset": "balanced_visual",
            "preset_label": "视觉综合",
            "weights": {"openclip": 1},
            "weight_source": "custom",
            "active_features": ["openclip"],
        },
        "feature_availability": [{"feature_id": "openclip", "label": "OpenCLIP", "available": True}],
        "weighted_similarity_summary": {"active_weight_total": 1, "normalized_weights": {"openclip": 1}},
        "missing_vector_policy": "skip",
        "large_scope_policy": "degraded",
        "algorithm_mode": "exact",
        "model_id": MODEL_ID,
        "qdrant_collection": QDRANT_COLLECTION,
        "total_images": 2,
        "vector_images": 2,
        "missing_vectors": 0,
        "clustered_images": 2,
        "singleton_images": 0,
        "cluster_count": 1,
        "map_layout": None,
        "map_nodes": [],
        "map_edges": [],
        "clusters": [
            {
                "cluster_id": "cluster-1",
                "label": "簇 1",
                "size": 2,
                "representative_asset_id": "a",
                "average_similarity": 0.96,
                "max_similarity": 0.99,
                "members": ["a", "b"],
                "preview_node_asset_ids": ["a", "b"],
                "similarity_to_representative": {"a": 1.0, "b": 0.99},
                "preview_edges": [{"source_asset_id": "a", "target_asset_id": "b", "similarity": 0.99}],
                "edge_count": 1,
            }
        ],
        "singletons": [],
        "warnings": [],
    }


class ImageClusterFoundationTests(unittest.TestCase):
    def test_final_publish_cancel_winner_leaves_no_run_file_or_artifact_event(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "archive.db"
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.executescript(SCHEMA)
            ensure_saved_views_schema(conn)
            conn.execute(
                """
                INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path, status)
                VALUES ('root-1', 'Root', '/library', '/sidecar', 'active')
                """
            )
            runtime = JobRuntimeService(conn)
            runtime.create_job(job_id="publish-cancel", job_kind="image_cluster", root_id="root-1")
            runtime.start_job("publish-cancel", phase="result_ready")
            conn.commit()
            result = {
                "job_id": "publish-cancel",
                "root_id": "root-1",
                "generated_at": "2026-07-10T00:00:00+00:00",
                "scope_hash": "scope",
                "scope_label": "Root",
                "tightness": "standard",
                "similarity_profile": {"preset": "balanced_visual", "weights": {}},
                "clusters": [],
                "singletons": [],
                "total_images": 0,
            }

            def write_then_cancel(staging_root: Path, payload: dict) -> Path:
                staged = write_image_cluster_result(staging_root, payload)
                control = sqlite3.connect(db_path)
                control.row_factory = sqlite3.Row
                try:
                    JobRuntimeService(control).request_cancel("publish-cancel", actor="race-test")
                    control.commit()
                finally:
                    control.close()
                return staged

            try:
                published = publish_image_cluster_result(
                    conn,
                    temp_dir=Path(temp),
                    job_id="publish-cancel",
                    result=result,
                    write_result=write_then_cancel,
                )
                job = runtime.get_job("publish-cancel")
                run_count = conn.execute(
                    "SELECT COUNT(*) AS count FROM image_cluster_runs WHERE job_id='publish-cancel'"
                ).fetchone()["count"]
                artifact_events = conn.execute(
                    "SELECT COUNT(*) AS count FROM job_events WHERE job_id='publish-cancel' AND event_type='artifacts_updated'"
                ).fetchone()["count"]
            finally:
                conn.close()

            self.assertFalse(published)
            self.assertEqual("cancelled", job["status"])
            self.assertEqual(0, run_count)
            self.assertEqual(0, artifact_events)
            self.assertFalse(image_cluster_result_path(Path(temp), "publish-cancel").exists())

    def test_failed_publisher_cleanup_preserves_later_committed_result(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "archive.db"
            first_conn = sqlite3.connect(db_path)
            first_conn.row_factory = sqlite3.Row
            first_conn.execute("PRAGMA foreign_keys = ON")
            first_conn.executescript(SCHEMA)
            ensure_saved_views_schema(first_conn)
            first_conn.execute(
                """
                INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path, status)
                VALUES ('root-1', 'Root', '/library', '/sidecar', 'active')
                """
            )
            first_runtime = JobRuntimeService(first_conn)
            first_runtime.create_job(job_id="publish-race", job_kind="image_cluster", root_id="root-1")
            first_runtime.start_job("publish-race", phase="result_ready")
            first_conn.commit()
            second_conn = sqlite3.connect(db_path)
            second_conn.row_factory = sqlite3.Row
            second_result = _minimal_publish_result("publish-race", publisher="second")
            first_result = _minimal_publish_result("publish-race", publisher="first")
            original_complete = cluster_run_module.complete_image_cluster_job
            original_cleanup = cluster_run_module._cleanup_published_result
            complete_calls = 0
            second_published = False

            def fail_first_completion(*args, **kwargs):
                nonlocal complete_calls
                complete_calls += 1
                if complete_calls == 1:
                    raise RuntimeError("first publisher commit failed")
                return original_complete(*args, **kwargs)

            def publish_second_before_cleanup(cleanup_conn, *, job_id: str, final_path: Path) -> None:
                nonlocal second_published
                second_published = publish_image_cluster_result(
                    second_conn,
                    temp_dir=Path(temp),
                    job_id=job_id,
                    result=second_result,
                    write_result=write_image_cluster_result,
                )
                original_cleanup(cleanup_conn, job_id=job_id, final_path=final_path)

            try:
                with (
                    patch.object(cluster_run_module, "complete_image_cluster_job", side_effect=fail_first_completion),
                    patch.object(cluster_run_module, "_cleanup_published_result", side_effect=publish_second_before_cleanup),
                ):
                    with self.assertRaisesRegex(RuntimeError, "first publisher commit failed"):
                        publish_image_cluster_result(
                            first_conn,
                            temp_dir=Path(temp),
                            job_id="publish-race",
                            result=first_result,
                            write_result=write_image_cluster_result,
                        )
                job = first_runtime.get_job("publish-race")
                run_count = first_conn.execute(
                    "SELECT COUNT(*) AS count FROM image_cluster_runs WHERE job_id='publish-race'"
                ).fetchone()["count"]
                event_counts = {
                    row["event_type"]: row["count"]
                    for row in first_conn.execute(
                        """
                        SELECT event_type, COUNT(*) AS count
                        FROM job_events
                        WHERE job_id='publish-race' AND event_type IN ('completed', 'artifacts_updated')
                        GROUP BY event_type
                        """
                    ).fetchall()
                }
                saved = read_image_cluster_result(Path(temp), "publish-race")
            finally:
                second_conn.close()
                first_conn.close()

            self.assertTrue(second_published)
            self.assertEqual("completed", job["status"])
            self.assertEqual("second", saved["publisher"])
            self.assertEqual(1, run_count)
            self.assertEqual({"artifacts_updated": 1, "completed": 1}, event_counts)

    def test_publish_preparation_does_not_swallow_rollback_failure(self) -> None:
        conn = make_conn()
        runtime = JobRuntimeService(conn)
        runtime.create_job(job_id="prepare-rollback", job_kind="image_cluster", root_id="root-1")
        runtime.start_job("prepare-rollback", phase="result_ready")
        conn.commit()

        class RollbackFailingConnection:
            def __init__(self, inner):
                self.inner = inner

            def __getattr__(self, name):
                return getattr(self.inner, name)

            def rollback(self) -> None:
                self.inner.rollback()
                raise sqlite3.OperationalError("forced rollback failure")

        try:
            with self.assertRaises(cluster_run_module._PreparedImageClusterResult) as raised:
                cluster_run_module._prepare_image_cluster_result(
                    RollbackFailingConnection(conn),
                    job_id="prepare-rollback",
                    result=_minimal_publish_result("prepare-rollback", publisher="test"),
                )
            run_count = conn.execute(
                "SELECT COUNT(*) AS count FROM image_cluster_runs WHERE job_id='prepare-rollback'"
            ).fetchone()["count"]
        finally:
            conn.close()

        self.assertIsInstance(raised.exception.__cause__, sqlite3.OperationalError)
        self.assertEqual(0, run_count)

    def test_persisted_cluster_run_reuses_canonical_group_and_decisions(self) -> None:
        conn = make_conn()
        try:
            add_asset(conn, "a", relative_path="a.jpg")
            add_asset(conn, "b", relative_path="b.jpg")
            first = persisted_cluster_result("job-first")
            first_run_id = create_run_from_result(conn, first)
            first_group = first["clusters"][0]
            record_group_decision(conn, run_id=first_run_id, group_id=first_group["cluster_id"], decision="ignore")

            second = persisted_cluster_result("job-second", generated_at="2026-05-31T12:05:00+00:00")
            second_run_id = create_run_from_result(conn, second)
            second_group = second["clusters"][0]

            self.assertNotEqual(first_run_id, second_run_id)
            self.assertNotEqual(first_group["cluster_id"], second_group["cluster_id"])
            self.assertEqual(first_group["canonical_group_id"], second_group["canonical_group_id"])
            self.assertEqual("ignored", second_group["status"])
            explanation = conn.execute(
                "SELECT explanation_json FROM image_cluster_edges WHERE run_id=?",
                (second_run_id,),
            ).fetchone()["explanation_json"]
            self.assertNotIn("vector", explanation.lower())
        finally:
            conn.close()

    def test_in_memory_retrieve_vectors_preserves_requested_order_and_skips_missing(self) -> None:
        store = InMemoryVectorStore()
        store.upsert_embedding(QDRANT_COLLECTION, "b", [0.0, 1.0], {"asset_id": "asset-b"})
        store.upsert_embedding(QDRANT_COLLECTION, "a", [1.0, 0.0], {"asset_id": "asset-a"})

        records = store.retrieve_vectors(QDRANT_COLLECTION, ["a", "missing", "b"])

        self.assertEqual(["a", "b"], [record.embedding_id for record in records])
        self.assertEqual([[1.0, 0.0], [0.0, 1.0]], [record.vector for record in records])
        self.assertEqual({"a", "b"}, store.points_exist(QDRANT_COLLECTION, ["a", "missing", "b"]))

    def test_scope_collects_current_folder_images_only(self) -> None:
        conn = make_conn()
        try:
            add_asset(conn, "image-a", relative_path="shoot/a.jpg")
            add_asset(conn, "image-b", relative_path="other/b.jpg")
            add_asset(conn, "video-c", relative_path="shoot/c.mp4", media_type="video", file_format="mp4")
            add_asset(conn, "missing-d", relative_path="shoot/d.jpg", file_status="missing")

            rows = collect_image_cluster_scope(
                conn,
                ImageClusterScopeRequest(root_id="root-1", folder_path="shoot"),
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )

            self.assertEqual(["image-a"], [row["asset_id"] for row in rows])
        finally:
            conn.close()

    def test_scope_preserves_search_asset_id_order_and_filters_non_images(self) -> None:
        conn = make_conn()
        try:
            add_asset(conn, "image-a", relative_path="a.jpg")
            add_asset(conn, "image-b", relative_path="b.jpg")
            add_asset(conn, "video-c", relative_path="c.mp4", media_type="video", file_format="mp4")

            rows = collect_image_cluster_scope(
                conn,
                ImageClusterScopeRequest(root_id="root-1", asset_ids=["image-b", "video-c", "image-a"]),
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )

            self.assertEqual(["image-b", "image-a"], [row["asset_id"] for row in rows])
        finally:
            conn.close()

    def test_scope_applies_saved_and_quick_views(self) -> None:
        conn = make_conn()
        try:
            add_asset(conn, "jpg-a", relative_path="a.jpg", file_format="jpg")
            add_asset(conn, "raw-b", relative_path="b.dng", file_format="dng")
            add_asset(conn, "no-vector", relative_path="c.jpg", current_embedding=False)
            view = create_saved_view(
                conn,
                name="RAW only",
                query_json={"file_format_include": ["dng"]},
                sort_by="filename",
                sort_dir="asc",
            )

            saved_rows = collect_image_cluster_scope(
                conn,
                ImageClusterScopeRequest(root_id="root-1", saved_view_id=view["saved_view_id"]),
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )
            quick_rows = collect_image_cluster_scope(
                conn,
                ImageClusterScopeRequest(root_id="root-1", quick_view_id="missing_vectors"),
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )

            self.assertEqual(["raw-b"], [row["asset_id"] for row in saved_rows])
            self.assertEqual(["no-vector"], [row["asset_id"] for row in quick_rows])
            self.assertEqual("保存视图", image_cluster_scope_label(ImageClusterScopeRequest(root_id="root-1", saved_view_id=view["saved_view_id"])))
            self.assertEqual("快捷视图：缺向量", image_cluster_scope_label(ImageClusterScopeRequest(root_id="root-1", quick_view_id="missing_vectors")))
        finally:
            conn.close()

    def test_scope_hash_changes_when_asset_signature_changes(self) -> None:
        conn = make_conn()
        try:
            add_asset(conn, "image-a", relative_path="a.jpg")
            request = ImageClusterScopeRequest(root_id="root-1")
            first_rows = collect_image_cluster_scope(conn, request, model_id=MODEL_ID, qdrant_collection=QDRANT_COLLECTION)
            first_hash = image_cluster_scope_hash(request, first_rows, model_id=MODEL_ID, qdrant_collection=QDRANT_COLLECTION)

            conn.execute("UPDATE assets SET content_signature='changed' WHERE asset_id='image-a'")
            second_rows = collect_image_cluster_scope(conn, request, model_id=MODEL_ID, qdrant_collection=QDRANT_COLLECTION)
            second_hash = image_cluster_scope_hash(request, second_rows, model_id=MODEL_ID, qdrant_collection=QDRANT_COLLECTION)

            self.assertNotEqual(first_hash, second_hash)
        finally:
            conn.close()

    def test_build_cluster_result_uses_exact_clustering_and_omits_vectors(self) -> None:
        conn = make_conn()
        try:
            for asset_id in ("a1", "a2", "b1", "b2", "solo"):
                add_asset(conn, asset_id, relative_path=f"{asset_id}.jpg")
            store = InMemoryVectorStore()
            vectors = {
                "a1": [1.0, 0.0, 0.0],
                "a2": [0.995, 0.1, 0.0],
                "b1": [0.0, 1.0, 0.0],
                "b2": [0.1, 0.995, 0.0],
                "solo": [0.0, 0.0, 1.0],
            }
            for asset_id, vector in vectors.items():
                store.upsert_embedding(QDRANT_COLLECTION, f"embed-{asset_id}", vector, {"asset_id": asset_id})
            request = ImageClusterScopeRequest(root_id="root-1", tightness="standard")
            assets = collect_image_cluster_scope(conn, request, model_id=MODEL_ID, qdrant_collection=QDRANT_COLLECTION)
            embeddings, missing = collect_active_image_embeddings(
                conn,
                assets,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )
            records = store.retrieve_vectors(QDRANT_COLLECTION, [row["embedding_id"] for row in embeddings])

            result = build_image_cluster_result(
                job_id="job-1",
                request=ImageClusterScopeRequest(root_id="root-1", quick_view_id="missing_vectors"),
                assets=assets,
                embedding_rows=embeddings,
                vector_records=records,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
                generated_at="2026-05-31 12:00:00",
            )

            self.assertEqual(set(), missing)
            self.assertEqual("exact", result["algorithm_mode"])
            self.assertEqual(2, result["cluster_count"])
            self.assertEqual(4, result["clustered_images"])
            self.assertEqual(["solo"], result["singletons"])
            self.assertFalse("vector" in result["clusters"][0])
            self.assertTrue(result["clusters"][0]["preview_edges"])
            self.assertEqual(5, result["map_layout"]["point_count"])
            self.assertEqual(42, result["map_layout"]["random_seed"])
            self.assertEqual("unit_cube", result["map_layout"]["coordinate_space"])
            self.assertEqual(5, len(result["map_nodes"]))
            self.assertTrue(
                all(
                    0.0 <= node["x"] <= 1.0
                    and 0.0 <= node["y"] <= 1.0
                    and 0.0 <= node["z"] <= 1.0
                    for node in result["map_nodes"]
                )
            )
            self.assertFalse("vector" in str(result["map_nodes"]))
        finally:
            conn.close()

    def test_layout_uses_a_true_three_dimensional_coordinate_space(self) -> None:
        similarity = np.eye(4, dtype=np.float32)

        coordinates, method, warnings = image_clusters_module._layout_coordinates(similarity)

        self.assertEqual("classical_mds_small", method)
        self.assertEqual([], warnings)
        self.assertEqual(4, len(coordinates))
        self.assertTrue(all(len(point) == 3 for point in coordinates))
        self.assertTrue(all(0.0 <= axis <= 1.0 for point in coordinates for axis in point))
        self.assertGreater(max(point[2] for point in coordinates) - min(point[2] for point in coordinates), 0.5)

    def test_layout_falls_back_when_umap_subprocess_native_crashes(self) -> None:
        size = 12
        similarity = np.full((size, size), 0.5, dtype=np.float32)
        np.fill_diagonal(similarity, 1.0)
        completed = subprocess.CompletedProcess(
            args=["python", "-m", "backend.app.domains.assets.umap_layout_worker"],
            returncode=0xC06D007F,
            stdout="",
            stderr="native crash",
        )

        with patch("backend.app.domains.assets.image_clusters.subprocess.run", return_value=completed):
            image_clusters_module._UMAP_SUBPROCESS_FAILURE_REASON = None
            try:
                coordinates, method, warnings = image_clusters_module._layout_coordinates(similarity)
            finally:
                image_clusters_module._UMAP_SUBPROCESS_FAILURE_REASON = None

        self.assertEqual("classical_mds_fallback", method)
        self.assertEqual(size, len(coordinates))
        self.assertTrue(any("0xc06d007f" in warning.lower() for warning in warnings))
        self.assertTrue(all(0.0 <= x <= 1.0 and 0.0 <= y <= 1.0 and 0.0 <= z <= 1.0 for x, y, z in coordinates))

    def test_exact_clustering_reports_missing_scipy_clearly(self) -> None:
        conn = make_conn()
        try:
            for asset_id in ("a", "b"):
                add_asset(conn, asset_id, relative_path=f"{asset_id}.jpg")
            store = InMemoryVectorStore()
            store.upsert_embedding(QDRANT_COLLECTION, "embed-a", [1.0, 0.0], {"asset_id": "a"})
            store.upsert_embedding(QDRANT_COLLECTION, "embed-b", [0.99, 0.01], {"asset_id": "b"})
            request = ImageClusterScopeRequest(root_id="root-1")
            assets = collect_image_cluster_scope(conn, request, model_id=MODEL_ID, qdrant_collection=QDRANT_COLLECTION)
            embeddings, _missing = collect_active_image_embeddings(
                conn,
                assets,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )
            records = store.retrieve_vectors(QDRANT_COLLECTION, [row["embedding_id"] for row in embeddings])
            real_import = __import__

            def fail_scipy_import(name, globals=None, locals=None, fromlist=(), level=0):  # noqa: A002
                if str(name).startswith("scipy"):
                    raise ImportError("scipy missing")
                return real_import(name, globals, locals, fromlist, level)

            with patch("builtins.__import__", side_effect=fail_scipy_import):
                with self.assertRaisesRegex(RuntimeError, "缺少 SciPy"):
                    build_image_cluster_result(
                        job_id="job-1",
                        request=request,
                        assets=assets,
                        embedding_rows=embeddings,
                        vector_records=records,
                        model_id=MODEL_ID,
                        qdrant_collection=QDRANT_COLLECTION,
                        generated_at="2026-05-31 12:00:00",
                    )
        finally:
            conn.close()

    def test_build_cluster_result_skips_mixed_vector_dimensions(self) -> None:
        conn = make_conn()
        try:
            for asset_id in ("a", "b", "bad-dim"):
                add_asset(conn, asset_id, relative_path=f"{asset_id}.jpg")
            store = InMemoryVectorStore()
            store.upsert_embedding(QDRANT_COLLECTION, "embed-a", [1.0, 0.0, 0.0], {"asset_id": "a"})
            store.upsert_embedding(QDRANT_COLLECTION, "embed-b", [0.995, 0.1, 0.0], {"asset_id": "b"})
            store.upsert_embedding(QDRANT_COLLECTION, "embed-bad-dim", [1.0, 0.0], {"asset_id": "bad-dim"})
            request = ImageClusterScopeRequest(root_id="root-1", tightness="standard")
            assets = collect_image_cluster_scope(conn, request, model_id=MODEL_ID, qdrant_collection=QDRANT_COLLECTION)
            embeddings, _missing = collect_active_image_embeddings(
                conn,
                assets,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )
            records = store.retrieve_vectors(QDRANT_COLLECTION, [row["embedding_id"] for row in embeddings])

            result = build_image_cluster_result(
                job_id="job-1",
                request=request,
                assets=assets,
                embedding_rows=embeddings,
                vector_records=records,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
                generated_at="2026-05-31 12:00:00",
            )

            self.assertEqual(2, result["vector_images"])
            self.assertEqual(1, result["missing_vectors"])
            self.assertEqual(["有 1 张图片的向量维度与当前模型不一致，已跳过。"], result["warnings"])
            self.assertEqual(1, result["cluster_count"])
            self.assertEqual(2, result["clustered_images"])
            self.assertEqual([], result["singletons"])
        finally:
            conn.close()

    def test_build_cluster_result_reports_progress_inside_long_compute(self) -> None:
        conn = make_conn()
        try:
            for asset_id in ("a", "b", "c"):
                add_asset(conn, asset_id, relative_path=f"{asset_id}.jpg")
            store = InMemoryVectorStore()
            store.upsert_embedding(QDRANT_COLLECTION, "embed-a", [1.0, 0.0], {"asset_id": "a"})
            store.upsert_embedding(QDRANT_COLLECTION, "embed-b", [0.99, 0.1], {"asset_id": "b"})
            store.upsert_embedding(QDRANT_COLLECTION, "embed-c", [0.0, 1.0], {"asset_id": "c"})
            request = ImageClusterScopeRequest(root_id="root-1", tightness="standard")
            assets = collect_image_cluster_scope(conn, request, model_id=MODEL_ID, qdrant_collection=QDRANT_COLLECTION)
            embeddings, _missing = collect_active_image_embeddings(
                conn,
                assets,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )
            records = store.retrieve_vectors(QDRANT_COLLECTION, [row["embedding_id"] for row in embeddings])
            progress: list[tuple[str, int, int, dict[str, object]]] = []

            build_image_cluster_result(
                job_id="progress-job",
                request=request,
                assets=assets,
                embedding_rows=embeddings,
                vector_records=records,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
                generated_at="2026-05-31 12:00:00",
                progress_callback=lambda phase, processed, total, extra: progress.append((phase, processed, total, extra)),
            )

            phases = [item[0] for item in progress]
            self.assertIn("clustering_similarity", phases)
            self.assertIn("clustering_exact", phases)
            self.assertIn("map_layout", phases)
            self.assertTrue(any(item[3].get("phase_label") == "正在计算加权相似度" for item in progress))
            self.assertTrue(any(item[1] == item[2] and item[2] > 0 for item in progress if item[0] == "map_layout"))
        finally:
            conn.close()

    def test_build_cluster_result_warns_when_qdrant_point_is_missing(self) -> None:
        conn = make_conn()
        try:
            for asset_id in ("a", "missing-point"):
                add_asset(conn, asset_id, relative_path=f"{asset_id}.jpg")
            store = InMemoryVectorStore()
            store.upsert_embedding(QDRANT_COLLECTION, "embed-a", [1.0, 0.0], {"asset_id": "a"})
            request = ImageClusterScopeRequest(root_id="root-1", tightness="standard")
            assets = collect_image_cluster_scope(conn, request, model_id=MODEL_ID, qdrant_collection=QDRANT_COLLECTION)
            embeddings, _missing = collect_active_image_embeddings(
                conn,
                assets,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )
            records = store.retrieve_vectors(QDRANT_COLLECTION, [row["embedding_id"] for row in embeddings])

            result = build_image_cluster_result(
                job_id="job-1",
                request=request,
                assets=assets,
                embedding_rows=embeddings,
                vector_records=records,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
                generated_at="2026-05-31 12:00:00",
            )

            self.assertEqual(1, result["vector_images"])
            self.assertEqual(1, result["missing_vectors"])
            self.assertEqual(["有 1 张图片有向量记录，但 Qdrant 向量点不可读取，已按缺向量跳过。"], result["warnings"])
            self.assertEqual(["missing-point"], result["missing_asset_ids"])
        finally:
            conn.close()

    def test_build_cluster_result_uses_quick_view_scope_label(self) -> None:
        request = ImageClusterScopeRequest(root_id="root-1", quick_view_id="missing_vectors")

        result = build_image_cluster_result(
            job_id="job-1",
            request=request,
            assets=[],
            embedding_rows=[],
            vector_records=[],
            model_id=MODEL_ID,
            qdrant_collection=QDRANT_COLLECTION,
            generated_at="2026-05-31 12:00:00",
        )

        self.assertEqual("快捷视图：缺向量", result["scope_label"])

    def test_build_cluster_result_carries_similarity_profile_without_changing_algorithm(self) -> None:
        request = ImageClusterScopeRequest(
            root_id="root-1",
            similarity_preset="near_duplicate",
            similarity_weights={"openclip": 10, "dinov2": 15, "unknown": 99},
            missing_vector_policy="skip",
            large_scope_policy="degraded",
        )

        result = build_image_cluster_result(
            job_id="job-1",
            request=request,
            assets=[],
            embedding_rows=[],
            vector_records=[],
            model_id=MODEL_ID,
            qdrant_collection=QDRANT_COLLECTION,
            generated_at="2026-05-31 12:00:00",
        )

        self.assertEqual("near_duplicate", result["similarity_profile"]["preset"])
        self.assertEqual("custom", result["similarity_profile"]["weight_source"])
        self.assertEqual(10.0, result["similarity_profile"]["weights"]["openclip"])
        self.assertNotIn("unknown", result["similarity_profile"]["weights"])
        self.assertEqual(["openclip"], list(result["weighted_similarity_summary"]["normalized_weights"].keys()))
        self.assertEqual("skip", result["missing_vector_policy"])
        self.assertEqual("degraded", result["large_scope_policy"])

    def test_feature_availability_reports_dinov2_vector_gaps(self) -> None:
        request = ImageClusterScopeRequest(root_id="root-1")

        result = build_image_cluster_result(
            job_id="job-1",
            request=request,
            assets=[{"asset_id": "a"}, {"asset_id": "b"}],
            embedding_rows=[],
            vector_records=[],
            model_id=MODEL_ID,
            qdrant_collection=QDRANT_COLLECTION,
            generated_at="2026-05-31 12:00:00",
            feature_availability=[
                {
                    "feature_id": "openclip",
                    "label": "OpenCLIP",
                    "available": True,
                    "reason": "ok",
                    "available_images": 2,
                    "missing_images": 0,
                },
                {
                    "feature_id": "dinov2",
                    "label": "DINOv2",
                    "available": True,
                    "reason": "partial",
                    "available_images": 1,
                    "missing_images": 1,
                },
            ],
        )

        availability = {item["feature_id"]: item for item in result["feature_availability"]}
        self.assertEqual(1, availability["dinov2"]["missing_images"])
        self.assertIn("dinov2", result["weighted_similarity_summary"]["normalized_weights"])

    def test_weighted_similarity_presets_change_cluster_membership(self) -> None:
        conn = make_conn()
        try:
            for asset_id in ("a", "b", "c", "d"):
                add_asset(conn, asset_id, relative_path=f"{asset_id}.jpg")
            store = InMemoryVectorStore()
            vectors = {
                "a": [1.0, 0.0],
                "b": [0.999, 0.045],
                "c": [0.5, 0.866],
                "d": [0.49, 0.872],
            }
            for asset_id, vector in vectors.items():
                store.upsert_embedding(QDRANT_COLLECTION, f"embed-{asset_id}", vector, {"asset_id": asset_id})
            assets = collect_image_cluster_scope(
                conn,
                ImageClusterScopeRequest(root_id="root-1"),
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )
            embeddings, _missing = collect_active_image_embeddings(
                conn,
                assets,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )
            records = store.retrieve_vectors(QDRANT_COLLECTION, [row["embedding_id"] for row in embeddings])
            temporary_features = {
                "a": {"features": {"color": [1.0, 0.0]}},
                "b": {"features": {"color": [0.0, 1.0]}},
                "c": {"features": {"color": [1.0, 0.0]}},
                "d": {"features": {"color": [0.0, 1.0]}},
            }

            semantic_request = ImageClusterScopeRequest(root_id="root-1", similarity_preset="semantic")
            color_request = ImageClusterScopeRequest(root_id="root-1", similarity_preset="color_mood")
            semantic = build_image_cluster_result(
                job_id="semantic",
                request=semantic_request,
                assets=assets,
                embedding_rows=embeddings,
                vector_records=records,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
                generated_at="2026-05-31 12:00:00",
                feature_availability=image_cluster_feature_availability(
                    semantic_request,
                    vector_feature_counts={"openclip": 4, "color": 4},
                    total_images=4,
                ),
                temporary_feature_sets=temporary_features,
            )
            color = build_image_cluster_result(
                job_id="color",
                request=color_request,
                assets=assets,
                embedding_rows=embeddings,
                vector_records=records,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
                generated_at="2026-05-31 12:00:00",
                feature_availability=image_cluster_feature_availability(
                    color_request,
                    vector_feature_counts={"openclip": 4, "color": 4},
                    total_images=4,
                ),
                temporary_feature_sets=temporary_features,
            )

            semantic_members = {frozenset(cluster["members"]) for cluster in semantic["clusters"]}
            color_members = {frozenset(cluster["members"]) for cluster in color["clusters"]}
            self.assertIn(frozenset({"a", "b"}), semantic_members)
            self.assertIn(frozenset({"c", "d"}), semantic_members)
            self.assertIn(frozenset({"b", "d"}), color_members)
            self.assertNotEqual(semantic_members, color_members)
        finally:
            conn.close()

    def test_missing_weighted_feature_pair_renormalizes_to_available_features(self) -> None:
        conn = make_conn()
        try:
            for asset_id in ("a", "b"):
                add_asset(conn, asset_id, relative_path=f"{asset_id}.jpg")
            store = InMemoryVectorStore()
            store.upsert_embedding(QDRANT_COLLECTION, "embed-a", [1.0, 0.0], {"asset_id": "a"})
            store.upsert_embedding(QDRANT_COLLECTION, "embed-b", [0.99, 0.1], {"asset_id": "b"})
            request = ImageClusterScopeRequest(
                root_id="root-1",
                similarity_weights={"openclip": 1, "color": 99},
            )
            assets = collect_image_cluster_scope(conn, request, model_id=MODEL_ID, qdrant_collection=QDRANT_COLLECTION)
            embeddings, _missing = collect_active_image_embeddings(
                conn,
                assets,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )
            records = store.retrieve_vectors(QDRANT_COLLECTION, [row["embedding_id"] for row in embeddings])

            result = build_image_cluster_result(
                job_id="renormalized",
                request=request,
                assets=assets,
                embedding_rows=embeddings,
                vector_records=records,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
                generated_at="2026-05-31 12:00:00",
                feature_availability=image_cluster_feature_availability(
                    request,
                    vector_feature_counts={"openclip": 2, "color": 1},
                    total_images=2,
                ),
                temporary_feature_sets={"a": {"features": {"color": [1.0, 0.0]}}},
            )

            self.assertEqual(1, result["cluster_count"])
            self.assertEqual({"openclip", "color"}, set(result["weighted_similarity_summary"]["normalized_weights"]))
            self.assertNotIn("vector", str(result["clusters"]))
        finally:
            conn.close()

    def test_tightness_changes_cluster_granularity(self) -> None:
        conn = make_conn()
        try:
            for asset_id in ("a", "b"):
                add_asset(conn, asset_id, relative_path=f"{asset_id}.jpg")
            store = InMemoryVectorStore()
            store.upsert_embedding(QDRANT_COLLECTION, "embed-a", [1.0, 0.0], {"asset_id": "a"})
            store.upsert_embedding(QDRANT_COLLECTION, "embed-b", [0.9, 0.43589], {"asset_id": "b"})
            assets = collect_image_cluster_scope(
                conn,
                ImageClusterScopeRequest(root_id="root-1"),
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )
            embeddings, _missing = collect_active_image_embeddings(
                conn,
                assets,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )
            records = store.retrieve_vectors(QDRANT_COLLECTION, [row["embedding_id"] for row in embeddings])

            strict = build_image_cluster_result(
                job_id="strict",
                request=ImageClusterScopeRequest(root_id="root-1", tightness="strict"),
                assets=assets,
                embedding_rows=embeddings,
                vector_records=records,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
                generated_at="2026-05-31 12:00:00",
            )
            loose = build_image_cluster_result(
                job_id="loose",
                request=ImageClusterScopeRequest(root_id="root-1", tightness="loose"),
                assets=assets,
                embedding_rows=embeddings,
                vector_records=records,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
                generated_at="2026-05-31 12:00:00",
            )

            self.assertEqual(0, strict["cluster_count"])
            self.assertEqual(1, loose["cluster_count"])
        finally:
            conn.close()

    def test_cluster_members_are_ordered_by_representative_similarity(self) -> None:
        conn = make_conn()
        try:
            for asset_id in ("a", "b", "c", "d"):
                add_asset(conn, asset_id, relative_path=f"{asset_id}.jpg")
            store = InMemoryVectorStore()
            vectors = {
                "a": [1.0, 0.0],
                "b": [0.9999, 0.01],
                "c": [0.9998, 0.02],
                "d": [0.9997, 0.03],
            }
            for asset_id, vector in vectors.items():
                store.upsert_embedding(QDRANT_COLLECTION, f"embed-{asset_id}", vector, {"asset_id": asset_id})
            request = ImageClusterScopeRequest(root_id="root-1", tightness="standard")
            assets = collect_image_cluster_scope(conn, request, model_id=MODEL_ID, qdrant_collection=QDRANT_COLLECTION)
            embeddings, _missing = collect_active_image_embeddings(
                conn,
                assets,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )
            records = store.retrieve_vectors(QDRANT_COLLECTION, [row["embedding_id"] for row in embeddings])

            result = build_image_cluster_result(
                job_id="job-ordered",
                request=request,
                assets=assets,
                embedding_rows=embeddings,
                vector_records=records,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
                generated_at="2026-05-31 12:00:00",
            )

            cluster = result["clusters"][0]
            members = cluster["members"]
            similarities = cluster["similarity_to_representative"]
            scores = [similarities[asset_id] for asset_id in members]
            self.assertEqual(cluster["representative_asset_id"], members[0])
            self.assertEqual(sorted(scores, reverse=True), scores)
        finally:
            conn.close()

    def test_build_cluster_result_uses_approx_mode_above_threshold(self) -> None:
        conn = make_conn()
        try:
            for asset_id in ("a1", "a2", "b1"):
                add_asset(conn, asset_id, relative_path=f"{asset_id}.jpg")
            store = InMemoryVectorStore()
            store.upsert_embedding(QDRANT_COLLECTION, "embed-a1", [1.0, 0.0], {"asset_id": "a1"})
            store.upsert_embedding(QDRANT_COLLECTION, "embed-a2", [0.99, 0.1], {"asset_id": "a2"})
            store.upsert_embedding(QDRANT_COLLECTION, "embed-b1", [0.0, 1.0], {"asset_id": "b1"})
            request = ImageClusterScopeRequest(root_id="root-1", tightness="standard")
            assets = collect_image_cluster_scope(conn, request, model_id=MODEL_ID, qdrant_collection=QDRANT_COLLECTION)
            embeddings, _missing = collect_active_image_embeddings(
                conn,
                assets,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )
            records = store.retrieve_vectors(QDRANT_COLLECTION, [row["embedding_id"] for row in embeddings])

            result = build_image_cluster_result(
                job_id="job-approx",
                request=request,
                assets=assets,
                embedding_rows=embeddings,
                vector_records=records,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
                generated_at="2026-05-31 12:00:00",
                exact_limit=2,
            )

            self.assertEqual("approx", result["algorithm_mode"])
            self.assertEqual(1, result["cluster_count"])
            self.assertEqual(["b1"], result["singletons"])
        finally:
            conn.close()

    def test_image_cluster_result_poll_marks_stale_running_job_failed(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "archive.db"
            write_conn = sqlite3.connect(db_path)
            write_conn.row_factory = sqlite3.Row
            write_conn.execute("PRAGMA foreign_keys = ON")
            write_conn.executescript(SCHEMA)
            ensure_saved_views_schema(write_conn)
            write_conn.execute(
                """
                INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path, status)
                VALUES ('root-1', 'Root', '/library', '/sidecar', 'active')
                """
            )
            runtime = JobRuntimeService(write_conn)
            runtime.create_job(
                job_id="stale-cluster",
                job_kind="image_cluster",
                root_id="root-1",
                phase="clustering_exact",
                total_items=191,
                progress={
                    "scope_label": "测试目录",
                    "phase": "clustering_exact",
                    "phase_label": "正在计算相似簇",
                    "total_images": 191,
                    "vector_images": 191,
                    "missing_vectors": 0,
                    "processed": 191,
                    "total": 191,
                },
            )
            runtime.start_job("stale-cluster", phase="clustering_exact")
            runtime.set_job_counts("stale-cluster", processed_items=191)
            write_conn.execute(
                "UPDATE jobs SET created_at=datetime('now', '-1 hour'), started_at=datetime('now', '-1 hour'), last_heartbeat_at=datetime('now', '-1 hour') WHERE job_id='stale-cluster'"
            )
            write_conn.commit()

            def read_conn() -> sqlite3.Connection:
                conn = sqlite3.connect(db_path)
                conn.row_factory = sqlite3.Row
                return conn

            service = ImageClusterApiService(
                settings=Settings(
                    app_data=Path(temp),
                    qdrant_url="http://localhost:6333",
                    qdrant_collection=QDRANT_COLLECTION,
                    embedding_dim=32,
                    model_id=MODEL_ID,
                    bind_host="127.0.0.1",
                    bind_port=8001,
                    frontend_dist=Path(temp) / "frontend",
                ),
                lock=threading.RLock(),
                require_conn=lambda: write_conn,
                read_conn=read_conn,
                vector_store=InMemoryVectorStore(),
                embedder=SimpleNamespace(model_id=MODEL_ID),
                asset_service=SimpleNamespace(public_asset=lambda row, conn=None: dict(row)),
            )

            try:
                response = service.get_result("stale-cluster")
                row = JobRuntimeService(write_conn).get_job("stale-cluster")
            finally:
                write_conn.close()

            self.assertEqual("failed", response["job"]["status"])
            self.assertEqual("failed", row["phase"])
            self.assertIn("聚类任务长时间没有进度更新", row["error_message"])

    def test_image_cluster_compute_progress_honors_cancel_request(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "archive.db"
            write_conn = sqlite3.connect(db_path)
            write_conn.row_factory = sqlite3.Row
            write_conn.execute("PRAGMA foreign_keys = ON")
            write_conn.executescript(SCHEMA)
            ensure_saved_views_schema(write_conn)
            write_conn.execute(
                """
                INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path, status)
                VALUES ('root-1', 'Root', '/library', '/sidecar', 'active')
                """
            )
            add_asset(write_conn, "image-a", relative_path="a.jpg")
            runtime = JobRuntimeService(write_conn)
            runtime.create_job(job_id="cancel-cluster", job_kind="image_cluster", root_id="root-1", phase="clustering_exact")
            runtime.start_job("cancel-cluster", phase="clustering_exact")
            write_conn.commit()

            store = InMemoryVectorStore()
            store.upsert_embedding(QDRANT_COLLECTION, "embed-image-a", [1.0, 0.0], {"asset_id": "image-a"})

            def read_conn() -> sqlite3.Connection:
                conn = sqlite3.connect(db_path)
                conn.row_factory = sqlite3.Row
                return conn

            service = ImageClusterApiService(
                settings=Settings(
                    app_data=Path(temp),
                    qdrant_url="http://localhost:6333",
                    qdrant_collection=QDRANT_COLLECTION,
                    embedding_dim=32,
                    model_id=MODEL_ID,
                    bind_host="127.0.0.1",
                    bind_port=8001,
                    frontend_dist=Path(temp) / "frontend",
                ),
                lock=threading.RLock(),
                require_conn=lambda: write_conn,
                read_conn=read_conn,
                vector_store=store,
                embedder=SimpleNamespace(model_id=MODEL_ID),
                asset_service=SimpleNamespace(public_asset=lambda row, conn=None: dict(row)),
            )

            def fake_build_result(**kwargs):
                JobRuntimeService(write_conn).request_cancel("cancel-cluster")
                write_conn.commit()
                kwargs["progress_callback"]("clustering_similarity", 0, 1, {"phase_label": "正在计算加权相似度"})
                raise AssertionError("cancelled cluster jobs should stop before writing results")

            try:
                with patch("backend.app.domains.assets.image_cluster_service.build_image_cluster_result", side_effect=fake_build_result):
                    service.run_job("cancel-cluster", ImageClusterScopeRequest(root_id="root-1"))
                row = JobRuntimeService(write_conn).get_job("cancel-cluster")
            finally:
                write_conn.close()

            self.assertEqual("cancelled", row["status"])
            self.assertEqual("cancelled", row["phase"])

    def test_image_cluster_create_job_marks_failed_when_result_write_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "archive.db"
            write_conn = sqlite3.connect(db_path)
            write_conn.row_factory = sqlite3.Row
            write_conn.execute("PRAGMA foreign_keys = ON")
            write_conn.executescript(SCHEMA)
            ensure_saved_views_schema(write_conn)
            write_conn.execute(
                """
                INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path, status)
                VALUES ('root-1', 'Root', '/library', '/sidecar', 'active')
                """
            )
            add_asset(write_conn, "image-a", relative_path="a.jpg")
            write_conn.commit()

            store = InMemoryVectorStore()
            store.upsert_embedding(QDRANT_COLLECTION, "embed-image-a", [1.0, 0.0], {"asset_id": "image-a"})

            def read_conn() -> sqlite3.Connection:
                conn = sqlite3.connect(db_path)
                conn.row_factory = sqlite3.Row
                return conn

            service = ImageClusterApiService(
                settings=Settings(
                    app_data=Path(temp),
                    qdrant_url="http://localhost:6333",
                    qdrant_collection=QDRANT_COLLECTION,
                    embedding_dim=32,
                    model_id=MODEL_ID,
                    bind_host="127.0.0.1",
                    bind_port=8001,
                    frontend_dist=Path(temp) / "frontend",
                ),
                lock=threading.RLock(),
                require_conn=lambda: write_conn,
                read_conn=read_conn,
                vector_store=store,
                embedder=SimpleNamespace(model_id=MODEL_ID),
                asset_service=SimpleNamespace(public_asset=lambda row, conn=None: dict(row)),
            )

            try:
                with patch(
                    "backend.app.domains.assets.image_cluster_service.write_image_cluster_result",
                    side_effect=OSError("disk full"),
                ):
                    with self.assertRaisesRegex(OSError, "disk full"):
                        service.create_job({"root_id": "root-1"}, lambda _name, callback: callback())
                row = JobRuntimeService(write_conn).list_jobs(limit=1, job_kind="image_cluster")[0]
                write_conn.execute("UPDATE library_roots SET display_name='partial cluster write' WHERE root_id='root-1'")
                service.mark_failed(row["job_id"], RuntimeError("cluster failure boundary"))
                self.assertFalse(write_conn.in_transaction)
                persisted = read_conn()
                try:
                    persisted_root = persisted.execute("SELECT display_name FROM library_roots WHERE root_id='root-1'").fetchone()
                    persisted_job = persisted.execute(
                        "SELECT status, error_message FROM jobs WHERE job_id=?",
                        (row["job_id"],),
                    ).fetchone()
                finally:
                    persisted.close()
            finally:
                write_conn.close()

            self.assertIsNotNone(row)
            self.assertEqual("failed", row["status"])
            self.assertEqual("failed", row["phase"])
            self.assertIn("disk full", row["error_message"])
            self.assertEqual("Root", persisted_root["display_name"])
            self.assertEqual("failed", persisted_job["status"])
            self.assertIn("disk full", persisted_job["error_message"])
            self.assertNotIn("cluster failure boundary", persisted_job["error_message"])

    def test_cluster_result_round_trip_uses_temp_json(self) -> None:
        result = {
            "job_id": "job-temp",
            "clusters": [{"cluster_id": "cluster-1", "members": ["a", "b"], "preview_edges": []}],
            "singletons": ["c"],
        }
        with tempfile.TemporaryDirectory() as temp:
            path = write_image_cluster_result(Path(temp), result)
            loaded = read_image_cluster_result(Path(temp), "job-temp")

        self.assertTrue(str(path).endswith("image_clusters\\job-temp.json") or str(path).endswith("image_clusters/job-temp.json"))
        self.assertEqual(["c"], loaded["singletons"])
        self.assertIn("stale", loaded)

    def test_corrupt_cluster_result_prompts_reanalysis(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = image_cluster_result_path(Path(temp), "job-corrupt")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{not-json", encoding="utf-8")

            with self.assertRaisesRegex(FileNotFoundError, "重新分析"):
                read_image_cluster_result(Path(temp), "job-corrupt")


if __name__ == "__main__":
    unittest.main()
