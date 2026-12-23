from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import tempfile
import threading
import unittest

from backend.app.domains.assets.image_cluster_result_store import (
    image_cluster_result_path,
    read_image_cluster_result,
    write_image_cluster_result,
)
from backend.app.domains.assets.image_cluster_repository import (
    create_run_from_result,
    result_payload_for_run,
)
from backend.app.domains.assets.image_cluster_service import ImageClusterApiService
from backend.app.domains.assets.image_cluster_service_run import publish_image_cluster_result
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.infrastructure.sqlite.database import connect_database, init_schema


class _AssetServiceStub:
    def public_asset(self, row, *, conn):
        del conn
        return {
            "asset_id": str(row["asset_id"]),
            "root_id": str(row["root_id"]),
            "relative_path": str(row["relative_path"]),
        }


class ImageClusterMapPersistenceTests(unittest.TestCase):
    def test_persistence_sanitizes_coordinates_and_drops_edges_without_map_nodes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_text:
            conn = connect_database(Path(temp_text) / "archive.db")
            try:
                init_schema(conn)
                self._seed_root_and_assets(conn)
                result = self._three_dimensional_result()
                result["map_nodes"][0].update(
                    {
                        "x": -4.0,
                        "y": float("nan"),
                        "z": float("inf"),
                        "similarity_to_representative": float("nan"),
                    }
                )
                result["map_nodes"][1]["x"] = 4.0
                result["map_edges"][0]["similarity"] = float("inf")
                result["map_edges"].append(
                    {
                        "cluster_id": "cluster-original",
                        "source_asset_id": "asset-a",
                        "target_asset_id": "asset-d",
                        "similarity": 0.75,
                    }
                )

                run_id = create_run_from_result(conn, result)
                conn.commit()
                restored = result_payload_for_run(conn, run_id)

                node_by_id = {node["asset_id"]: node for node in restored["map_nodes"]}
                self.assertEqual(
                    (0.0, 0.5, 0.5, None),
                    tuple(
                        node_by_id["asset-a"][key]
                        for key in ("x", "y", "z", "similarity_to_representative")
                    ),
                )
                self.assertEqual(1.0, node_by_id["asset-b"]["x"])
                self.assertEqual(1, len(restored["map_edges"]))
                self.assertEqual("asset-b", restored["map_edges"][0]["target_asset_id"])
                self.assertEqual(0.0, restored["map_edges"][0]["similarity"])
            finally:
                conn.close()

    def test_existing_run_can_backfill_map_with_canonical_group_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temp_text:
            conn = connect_database(Path(temp_text) / "archive.db")
            try:
                init_schema(conn)
                self._seed_root_and_assets(conn)
                initial = self._three_dimensional_result()
                initial.pop("map_layout")
                initial.pop("map_nodes")
                initial.pop("map_edges")
                run_id = create_run_from_result(conn, initial)
                conn.commit()
                self.assertEqual([], result_payload_for_run(conn, run_id)["map_nodes"])

                backfill = self._three_dimensional_result()
                self.assertEqual(run_id, create_run_from_result(conn, backfill))
                conn.commit()
                restored = result_payload_for_run(conn, run_id)

                group_id = restored["clusters"][0]["cluster_id"]
                self.assertEqual(group_id, restored["map_nodes"][0]["cluster_id"])
                self.assertEqual(group_id, restored["map_edges"][0]["cluster_id"])
                self.assertEqual([0.3, 0.6, 0.9], [node["z"] for node in restored["map_nodes"]])
            finally:
                conn.close()

    def test_database_fallback_restores_three_dimensional_map_after_json_is_deleted(self) -> None:
        with tempfile.TemporaryDirectory() as temp_text:
            temp_dir = Path(temp_text)
            db_path = temp_dir / "archive.db"
            conn = connect_database(db_path)
            try:
                init_schema(conn)
                self._seed_root_and_assets(conn)
                runtime = JobRuntimeService(conn)
                runtime.create_job(
                    job_id="map-persistence-job",
                    job_kind="image_cluster",
                    root_id="root-1",
                )
                runtime.start_job("map-persistence-job", phase="result_ready")
                conn.commit()

                result = self._three_dimensional_result()
                self.assertTrue(
                    publish_image_cluster_result(
                        conn,
                        temp_dir=temp_dir,
                        job_id="map-persistence-job",
                        result=result,
                        write_result=write_image_cluster_result,
                    )
                )
                published = read_image_cluster_result(temp_dir, "map-persistence-job")
                expected_layout = published["map_layout"]
                expected_nodes = published["map_nodes"]
                expected_edges = published["map_edges"]

                image_cluster_result_path(temp_dir, "map-persistence-job").unlink()
                service = ImageClusterApiService(
                    settings=SimpleNamespace(temp_dir=temp_dir),
                    lock=threading.RLock(),
                    require_conn=lambda: conn,
                    read_conn=lambda: connect_database(db_path),
                    vector_store=None,
                    embedder=None,
                    asset_service=_AssetServiceStub(),
                )
                restored = service.get_result("map-persistence-job")

                self.assertEqual(expected_layout, restored["map_layout"])
                self.assertEqual(expected_edges, restored["map_edges"])
                self.assertEqual(
                    expected_nodes,
                    [
                        {key: value for key, value in node.items() if key != "asset"}
                        for node in restored["map_nodes"]
                    ],
                )
                self.assertEqual(
                    {"x": 0.7, "y": 0.8, "z": 0.9, "role": "singleton"},
                    {
                        key: restored["map_nodes"][2][key]
                        for key in ("x", "y", "z", "role")
                    },
                )
                self.assertEqual(1, len(restored["singletons"]["preview_nodes"]))
            finally:
                conn.close()

    def test_schema_initialization_recreates_map_tables_for_an_existing_database(self) -> None:
        with tempfile.TemporaryDirectory() as temp_text:
            conn = connect_database(Path(temp_text) / "archive.db")
            try:
                init_schema(conn)
                conn.execute("DROP TABLE image_cluster_map_edges")
                conn.execute("DROP TABLE image_cluster_map_nodes")
                conn.execute("DROP TABLE image_cluster_map_layouts")
                conn.commit()

                init_schema(conn)

                tables = {
                    str(row["name"])
                    for row in conn.execute(
                        """
                        SELECT name
                        FROM sqlite_master
                        WHERE type='table' AND name LIKE 'image_cluster_map_%'
                        """
                    ).fetchall()
                }
                self.assertEqual(
                    {
                        "image_cluster_map_layouts",
                        "image_cluster_map_nodes",
                        "image_cluster_map_edges",
                    },
                    tables,
                )
            finally:
                conn.close()

    @staticmethod
    def _seed_root_and_assets(conn) -> None:
        conn.execute(
            """
            INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path, status)
            VALUES ('root-1', 'Root', '/library', '/sidecar', 'active')
            """
        )
        for asset_id in ("asset-a", "asset-b", "asset-c", "asset-d"):
            conn.execute(
                """
                INSERT INTO assets(
                  asset_id, root_id, relative_path, absolute_path_hash, size_bytes,
                  mtime_ns, file_format, media_type, content_signature
                )
                VALUES (?, 'root-1', ?, ?, 100, 1, 'jpg', 'image', ?)
                """,
                (
                    asset_id,
                    f"{asset_id}.jpg",
                    f"hash-{asset_id}",
                    f"signature-{asset_id}",
                ),
            )
        conn.commit()

    @staticmethod
    def _three_dimensional_result() -> dict:
        return {
            "version": 2,
            "job_id": "map-persistence-job",
            "root_id": "root-1",
            "generated_at": "2026-07-11T10:00:00+00:00",
            "scope_hash": "scope-map-persistence",
            "scope_label": "Root",
            "model_id": "model-test",
            "qdrant_collection": "collection-test",
            "tightness": "standard",
            "similarity_profile": {
                "preset": "balanced_visual",
                "weights": {"openclip": 1.0},
            },
            "algorithm_mode": "exact",
            "total_images": 3,
            "vector_images": 3,
            "missing_vectors": 0,
            "clustered_images": 2,
            "singleton_images": 1,
            "cluster_count": 1,
            "warnings": [],
            "map_layout": {
                "method": "umap",
                "random_seed": 42,
                "coordinate_space": "unit_cube",
                "point_count": 3,
            },
            "map_nodes": [
                {
                    "asset_id": "asset-a",
                    "cluster_id": "cluster-original",
                    "role": "representative",
                    "x": 0.1,
                    "y": 0.2,
                    "z": 0.3,
                    "similarity_to_representative": 1.0,
                },
                {
                    "asset_id": "asset-b",
                    "cluster_id": "cluster-original",
                    "role": "member",
                    "x": 0.4,
                    "y": 0.5,
                    "z": 0.6,
                    "similarity_to_representative": 0.91,
                },
                {
                    "asset_id": "asset-c",
                    "cluster_id": None,
                    "role": "singleton",
                    "x": 0.7,
                    "y": 0.8,
                    "z": 0.9,
                    "similarity_to_representative": None,
                },
            ],
            "map_edges": [
                {
                    "cluster_id": "cluster-original",
                    "source_asset_id": "asset-a",
                    "target_asset_id": "asset-b",
                    "similarity": 0.91,
                }
            ],
            "clusters": [
                {
                    "cluster_id": "cluster-original",
                    "label": "Group 1",
                    "size": 2,
                    "representative_asset_id": "asset-a",
                    "average_similarity": 0.91,
                    "max_similarity": 0.91,
                    "members": ["asset-a", "asset-b"],
                    "preview_node_asset_ids": ["asset-a", "asset-b"],
                    "similarity_to_representative": {
                        "asset-a": 1.0,
                        "asset-b": 0.91,
                    },
                    "preview_edges": [
                        {
                            "source_asset_id": "asset-a",
                            "target_asset_id": "asset-b",
                            "similarity": 0.91,
                        }
                    ],
                    "edge_count": 1,
                }
            ],
            "singletons": ["asset-c"],
        }


if __name__ == "__main__":
    unittest.main()
