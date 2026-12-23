from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace
import threading
import unittest

from backend.app.core.config import Settings
from backend.app.domains.assets.asset_service import ASSET_STATUS_QUERY_BATCH_SIZE, AssetService
from backend.app.domains.assets.image_cluster_embeddings import collect_active_image_embeddings
from backend.app.domains.assets.image_cluster_query_batches import IMAGE_CLUSTER_QUERY_BATCH_SIZE
from backend.app.domains.assets.image_cluster_scope import ImageClusterScopeRequest, collect_image_cluster_scope
from backend.app.domains.assets.image_cluster_service import ImageClusterApiService
from backend.app.domains.assets.image_cluster_service_responses import (
    IMAGE_CLUSTER_MAP_EDGE_RESPONSE_LIMIT,
    IMAGE_CLUSTER_MAP_NODE_RESPONSE_LIMIT,
    image_cluster_result_response,
)
from backend.app.infrastructure.vector_store import InMemoryVectorStore
from tests.test_image_clusters import QDRANT_COLLECTION, MODEL_ID, add_asset, make_conn


class ImageClusterResponseScalingTests(unittest.TestCase):
    def test_scope_and_embedding_queries_split_large_asset_id_lists(self) -> None:
        asset_count = IMAGE_CLUSTER_QUERY_BATCH_SIZE * 2 + 7
        conn = make_conn()
        try:
            asset_ids = [f"asset-{index:04d}" for index in range(asset_count)]
            for asset_id in asset_ids:
                add_asset(conn, asset_id)
            conn.commit()
            statements: list[str] = []
            conn.set_trace_callback(statements.append)

            assets = collect_image_cluster_scope(
                conn,
                ImageClusterScopeRequest(root_id="root-1", asset_ids=asset_ids),
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )
            embeddings, missing = collect_active_image_embeddings(
                conn,
                assets,
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )
            conn.set_trace_callback(None)

            expected_batches = math.ceil(asset_count / IMAGE_CLUSTER_QUERY_BATCH_SIZE)
            scope_selects = [statement for statement in statements if "FROM assets a" in statement]
            embedding_selects = [statement for statement in statements if "FROM embeddings e" in statement]
            self.assertEqual(asset_count, len(assets))
            self.assertEqual(asset_count, len(embeddings))
            self.assertEqual(set(), missing)
            self.assertEqual(expected_batches, len(scope_selects))
            self.assertEqual(expected_batches, len(embedding_selects))
        finally:
            conn.set_trace_callback(None)
            conn.close()

    def test_edge_cap_also_applies_below_the_node_cap(self) -> None:
        nodes = [
            {"asset_id": "asset-a", "role": "representative", "x": 0.2, "y": 0.3, "z": 0.4},
            {"asset_id": "asset-b", "role": "member", "x": 0.6, "y": 0.7, "z": 0.8},
        ]
        edge = {
            "source_asset_id": "asset-a",
            "target_asset_id": "asset-b",
            "similarity": 0.9,
        }
        result = {
            "map_layout": {"method": "exact", "point_count": 2},
            "map_nodes": nodes,
            "map_edges": [dict(edge) for _index in range(IMAGE_CLUSTER_MAP_EDGE_RESPONSE_LIMIT + 1)],
            "clusters": [],
            "singletons": [],
        }

        response = image_cluster_result_response(
            _completed_job(),
            {},
            result,
            load_assets=lambda asset_ids: {asset_id: {"asset_id": asset_id} for asset_id in asset_ids},
        )

        self.assertEqual(IMAGE_CLUSTER_MAP_EDGE_RESPONSE_LIMIT, len(response["map_edges"]))

    def test_large_map_response_is_bounded_deterministic_and_keeps_representatives(self) -> None:
        node_count = 3205
        representative_indices = (3180, 3190, 3195)
        nodes = [
            {
                "asset_id": f"asset-{index:04d}",
                "cluster_id": f"cluster-{index}" if index in representative_indices else None,
                "role": "representative" if index in representative_indices[1:] else "member",
                "x": (index % 17) / 16,
                "y": (index % 19) / 18,
                "z": (index % 23) / 22,
                "similarity_to_representative": 1.0 if index in representative_indices else None,
            }
            for index in range(node_count)
        ]
        representative_ids = [f"asset-{index:04d}" for index in representative_indices]
        clusters = [
            {
                "cluster_id": f"cluster-{index}",
                "representative_asset_id": asset_id,
                "preview_node_asset_ids": [],
                "members": [asset_id],
                "size": 1,
            }
            for index, asset_id in zip(representative_indices, representative_ids, strict=True)
        ]
        valid_edge = {
            "cluster_id": "cluster-3180",
            "source_asset_id": representative_ids[0],
            "target_asset_id": "asset-0000",
            "similarity": 0.95,
        }
        hidden_edge = {
            "cluster_id": "hidden",
            "source_asset_id": "asset-0000",
            "target_asset_id": "asset-2500",
            "similarity": 0.9,
        }
        result = {
            "run_id": "run-large",
            "tightness": "standard",
            "total_images": node_count,
            "vector_images": node_count,
            "clustered_images": len(representative_ids),
            "singleton_images": node_count - len(representative_ids),
            "cluster_count": len(clusters),
            "warnings": ["existing warning"],
            "map_layout": {"method": "landmark_umap", "coordinate_space": "unit_cube", "point_count": node_count},
            "map_nodes": nodes,
            "map_edges": [hidden_edge, *[dict(valid_edge) for _index in range(IMAGE_CLUSTER_MAP_EDGE_RESPONSE_LIMIT + 50)]],
            "clusters": clusters,
            "singletons": [],
        }
        non_empty_asset_loads: list[list[str]] = []

        def load_assets(asset_ids: list[str]):
            if asset_ids:
                non_empty_asset_loads.append(list(asset_ids))
            return {asset_id: {"asset_id": asset_id} for asset_id in asset_ids}

        first = image_cluster_result_response(_completed_job(), {}, result, load_assets=load_assets)
        second = image_cluster_result_response(_completed_job(), {}, result, load_assets=load_assets)

        first_ids = [str(node["asset_id"]) for node in first["map_nodes"]]
        self.assertEqual(IMAGE_CLUSTER_MAP_NODE_RESPONSE_LIMIT, len(first_ids))
        self.assertEqual(representative_ids, first_ids[: len(representative_ids)])
        self.assertTrue(set(representative_ids).issubset(first_ids))
        self.assertEqual(node_count, first["map_layout"]["point_count"])
        self.assertEqual(IMAGE_CLUSTER_MAP_EDGE_RESPONSE_LIMIT, len(first["map_edges"]))
        self.assertTrue(
            all(
                edge["source_asset_id"] in set(first_ids) and edge["target_asset_id"] in set(first_ids)
                for edge in first["map_edges"]
            )
        )
        self.assertNotIn(hidden_edge, first["map_edges"])
        self.assertEqual(first_ids, [str(node["asset_id"]) for node in second["map_nodes"]])
        self.assertEqual(first["map_edges"], second["map_edges"])
        self.assertTrue(any(str(node_count) in warning and "代表图优先" in warning for warning in first["warnings"]))
        self.assertEqual(2, len(non_empty_asset_loads))
        self.assertTrue(all(len(asset_ids) <= IMAGE_CLUSTER_MAP_NODE_RESPONSE_LIMIT for asset_ids in non_empty_asset_loads))

    def test_small_map_response_preserves_node_order_edges_and_warnings(self) -> None:
        nodes = [
            {"asset_id": f"asset-{index}", "role": "member", "x": index / 3, "y": 0.5, "z": 0.25}
            for index in range(3)
        ]
        dangling_edge = {
            "source_asset_id": "asset-0",
            "target_asset_id": "not-in-map",
            "similarity": 0.5,
        }
        result = {
            "map_layout": {"method": "exact", "point_count": 3},
            "map_nodes": nodes,
            "map_edges": [dangling_edge],
            "warnings": ["unchanged"],
            "clusters": [],
            "singletons": [],
        }

        response = image_cluster_result_response(
            _completed_job(),
            {},
            result,
            load_assets=lambda asset_ids: {asset_id: {"asset_id": asset_id} for asset_id in asset_ids},
        )

        self.assertEqual(["asset-0", "asset-1", "asset-2"], [node["asset_id"] for node in response["map_nodes"]])
        self.assertEqual([dangling_edge], response["map_edges"])
        self.assertEqual(["unchanged"], response["warnings"])
        self.assertEqual(3, response["map_layout"]["point_count"])

    def test_asset_map_status_queries_scale_by_batch_instead_of_asset_count(self) -> None:
        asset_count = 3001
        conn = make_conn()
        try:
            for index in range(asset_count):
                add_asset(conn, f"asset-{index:04d}")
            conn.commit()
            settings = Settings(
                app_data=Path(".test_tmp") / "cluster-response-scaling",
                qdrant_url="http://localhost:6333",
                qdrant_collection=QDRANT_COLLECTION,
                embedding_dim=32,
                model_id=MODEL_ID,
                bind_host="127.0.0.1",
                bind_port=8001,
                frontend_dist=Path(".test_tmp") / "frontend",
            )
            embedder = SimpleNamespace(model_id=MODEL_ID)
            lock = threading.RLock()
            asset_service = AssetService(
                settings=settings,
                lock=lock,
                require_conn=lambda: conn,
                read_conn=lambda: conn,
                embedder=embedder,
            )
            cluster_service = ImageClusterApiService(
                settings=settings,
                lock=lock,
                require_conn=lambda: conn,
                read_conn=lambda: conn,
                vector_store=InMemoryVectorStore(),
                embedder=embedder,
                asset_service=asset_service,
            )
            statements: list[str] = []
            conn.set_trace_callback(statements.append)
            assets = cluster_service._asset_map(conn, [f"asset-{index:04d}" for index in range(asset_count)])
            conn.set_trace_callback(None)

            selects = [statement for statement in statements if statement.lstrip().upper().startswith("SELECT")]
            expected_batches = math.ceil(asset_count / ASSET_STATUS_QUERY_BATCH_SIZE)
            asset_selects = [statement for statement in selects if "FROM assets a" in statement]
            thumbnail_selects = [statement for statement in selects if "FROM derived_artifacts" in statement]
            embedding_selects = [statement for statement in selects if "FROM embeddings" in statement]
            self.assertEqual(asset_count, len(assets))
            self.assertTrue(all(asset["thumbnail_status"] == "missing" for asset in assets.values()))
            self.assertTrue(all(asset["embedding_status"] == "indexed" for asset in assets.values()))
            self.assertEqual(expected_batches, len(asset_selects))
            self.assertEqual(expected_batches, len(thumbnail_selects))
            self.assertEqual(expected_batches, len(embedding_selects))
            self.assertLessEqual(len(selects), 3 * expected_batches)
            self.assertLess(len(selects), asset_count // 10)
        finally:
            conn.set_trace_callback(None)
            conn.close()


def _completed_job() -> dict[str, str]:
    return {
        "job_id": "job-large",
        "root_id": "root-1",
        "status": "completed",
        "phase": "result_ready",
    }


if __name__ == "__main__":
    unittest.main()
