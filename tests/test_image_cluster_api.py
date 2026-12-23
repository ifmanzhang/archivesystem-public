from __future__ import annotations

import threading
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.core.errors import NotFoundError
from backend.app.domains.assets.image_clusters import build_image_cluster_result, image_cluster_result_path
from backend.app.domains.assets.image_cluster_service import ImageClusterConflictError
from backend.app.domains.assets.saved_views import create_saved_view
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.infrastructure.sqlite.database import connect_database
from backend.app.infrastructure.vector_store import InMemoryVectorStore
from backend.app.service import ArchiveService
from backend.app.main import app
from tests.scanner_fixtures import make_archive_service, make_settings, temporary_directory, write_synthetic_jpeg


def _contains_schema_ref(schema, schema_name: str) -> bool:
    if isinstance(schema, dict):
        ref = schema.get("$ref")
        if isinstance(ref, str) and ref.rsplit("/", 1)[-1] == schema_name:
            return True
        return any(_contains_schema_ref(value, schema_name) for value in schema.values())
    if isinstance(schema, list):
        return any(_contains_schema_ref(value, schema_name) for value in schema)
    return False


def _add_vectors(service: ArchiveService, store: InMemoryVectorStore, vectors: dict[str, list[float]]) -> None:
    conn = service.require_conn()
    rows = conn.execute("SELECT asset_id, relative_path, content_signature FROM assets ORDER BY relative_path").fetchall()
    for row, vector in zip(rows, vectors.values()):
        asset_id = row["asset_id"]
        segment_id = f"cluster-segment-{asset_id}"
        embedding_id = f"cluster-embedding-{asset_id}"
        conn.execute(
            """
            INSERT INTO segments(segment_id, asset_id, segment_type, locator_json, status)
            VALUES (?, ?, 'image_primary', '{"role":"primary"}', 'active')
            """,
            (segment_id, asset_id),
        )
        conn.execute(
            """
            INSERT INTO embeddings(
              embedding_id, asset_id, segment_id, model_id, qdrant_collection,
              status, vector_dim, content_signature
            )
            VALUES (?, ?, ?, ?, ?, 'active', ?, ?)
            """,
            (
                embedding_id,
                asset_id,
                segment_id,
                service.embedder.model_id,
                service.settings.qdrant_collection,
                len(vector),
                row["content_signature"],
            ),
        )
        store.upsert_embedding(service.settings.qdrant_collection, embedding_id, vector, {"asset_id": asset_id})
    conn.commit()


class ImageClusterApiTests(unittest.TestCase):
    def test_cancel_large_scope_policy_does_not_create_a_job(self) -> None:
        with temporary_directory() as base_text:
            from pathlib import Path

            base = Path(base_text)
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            root = base / "library"
            root.mkdir()
            library_root = service.add_root(str(root))
            callbacks = []

            with self.assertRaisesRegex(ValueError, "不能用于创建聚类任务"):
                service.image_cluster_api_service().create_job(
                    {"root_id": library_root["root_id"], "large_scope_policy": "cancel"},
                    lambda _name, callback: callbacks.append(callback),
                )

            self.assertEqual([], callbacks)

    def test_cluster_pause_and_resume_does_not_hold_the_shared_connection_lock(self) -> None:
        with temporary_directory() as base_text:
            from pathlib import Path

            base = Path(base_text)
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "paused.jpg", (20, 40, 80))
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"], include_jpegs=True)
            callbacks = []
            cluster_service = service.image_cluster_api_service()
            job = cluster_service.create_job(
                {"root_id": library_root["root_id"]},
                lambda _name, callback: callbacks.append(callback),
            )
            build_ready = threading.Event()
            enter_safe_boundary = threading.Event()
            worker_errors: list[BaseException] = []

            def controlled_build(**kwargs):
                build_ready.set()
                if not enter_safe_boundary.wait(timeout=5):
                    raise TimeoutError("test did not release cluster progress boundary")
                kwargs["progress_callback"](
                    "clustering_exact",
                    0,
                    max(1, len(kwargs["assets"])),
                    {"phase_label": "正在计算相似簇"},
                )
                return build_image_cluster_result(**kwargs)

            def run_worker() -> None:
                try:
                    callbacks[0]()
                except BaseException as exc:
                    worker_errors.append(exc)

            with patch(
                "backend.app.domains.assets.image_cluster_service.build_image_cluster_result",
                side_effect=controlled_build,
            ):
                worker = threading.Thread(target=run_worker, daemon=True)
                worker.start()
                self.assertTrue(build_ready.wait(timeout=5))
                self.assertEqual("pausing", service.pause_job(job["job_id"])["status"])
                enter_safe_boundary.set()
                deadline = time.time() + 5
                status = ""
                while time.time() < deadline:
                    status = JobRuntimeService(service.require_conn()).get_job(job["job_id"])["status"]
                    if status == "paused":
                        break
                    time.sleep(0.02)
                self.assertEqual("paused", status)
                self.assertEqual("running", service.resume_job(job["job_id"])["status"])
                worker.join(timeout=10)

            self.assertFalse(worker.is_alive())
            self.assertEqual([], worker_errors)
            self.assertEqual("completed", JobRuntimeService(service.require_conn()).get_job(job["job_id"])["status"])

    def test_cancel_before_detached_cluster_worker_stays_cancelled(self) -> None:
        with temporary_directory() as base_text:
            from pathlib import Path

            base = Path(base_text)
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "queued.jpg", (20, 40, 80))
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"], include_jpegs=True)
            callbacks = []
            cluster_service = service.image_cluster_api_service()
            job = cluster_service.create_job(
                {"root_id": library_root["root_id"]},
                lambda _name, callback: callbacks.append(callback),
            )
            service.cancel_job(job["job_id"])

            callbacks[0]()

            runtime_job = JobRuntimeService(service.require_conn()).get_job(job["job_id"])
            self.assertEqual("cancelled", runtime_job["status"])
            self.assertEqual("cancelled", runtime_job["phase"])

    def test_image_cluster_job_runs_and_returns_group_page(self) -> None:
        with temporary_directory() as base_text:
            from pathlib import Path

            base = Path(base_text)
            store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), store)
            service.unlock()
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "a.jpg", (240, 20, 20))
            write_synthetic_jpeg(root / "b.jpg", (235, 25, 25))
            write_synthetic_jpeg(root / "c.jpg", (20, 20, 240))
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"], include_jpegs=True)
            _add_vectors(
                service,
                store,
                {
                    "a": [1.0, 0.0, 0.0],
                    "b": [0.99, 0.1, 0.0],
                    "c": [0.0, 1.0, 0.0],
                },
            )

            cluster_service = service.image_cluster_api_service()
            job = cluster_service.create_job({"root_id": library_root["root_id"]}, lambda _name, func: func())
            result = cluster_service.get_result(job["job_id"])

            self.assertEqual("completed", result["job"]["status"])
            self.assertTrue(result["job"]["result_ready"])
            self.assertTrue(result["run_id"])
            self.assertEqual(result["run_id"], result["job"]["run_id"])
            self.assertEqual(3, result["total_images"])
            self.assertEqual(1, result["cluster_count"])
            self.assertEqual(1, result["singleton_images"])
            runtime_job = JobRuntimeService(service.require_conn()).get_job(job["job_id"])
            self.assertEqual(runtime_job["total_items"], runtime_job["processed_items"])
            self.assertEqual(
                runtime_job["processed_items"],
                runtime_job["success_items"] + runtime_job["failed_items"] + runtime_job["skipped_items"],
            )
            self.assertFalse("vector" in result["clusters"][0])
            self.assertEqual(3, len(result["map_nodes"]))
            self.assertEqual("unit_cube", result["map_layout"]["coordinate_space"])
            self.assertTrue(all("z" in node for node in result["map_nodes"]))
            representative_node = next(node for node in result["map_nodes"] if node["role"] == "representative")
            self.assertIsNotNone(representative_node["asset"])
            self.assertIn("relative_path", representative_node["asset"])
            self.assertFalse("vector" in str(result["map_nodes"]))

            page = cluster_service.get_group_page(job["job_id"], result["clusters"][0]["cluster_id"], page=1, page_size=20)
            self.assertEqual(2, page["total"])
            self.assertEqual(2, len(page["nodes"]))
            singleton_page = cluster_service.get_singletons_page(job["job_id"], page=1, page_size=20)
            self.assertEqual("singletons", singleton_page["cluster_id"])
            self.assertEqual(1, singleton_page["total"])
            self.assertEqual(1, len(singleton_page["nodes"]))
            self.assertEqual("singleton", singleton_page["nodes"][0]["role"])

            run_id = result["run_id"]
            cluster_id = result["clusters"][0]["cluster_id"]
            run = cluster_service.get_run(run_id)
            self.assertEqual(run_id, run["run_id"])
            self.assertEqual(1, run["status_counts"]["total"])
            group_list = cluster_service.list_run_groups(run_id, status="pending")
            self.assertEqual(1, group_list["total"])
            self.assertEqual(cluster_id, group_list["items"][0]["cluster_id"])

            cluster_service.set_group_decision(run_id, cluster_id, "ignore")
            ignored_result = cluster_service.get_result(job["job_id"])
            self.assertEqual("ignored", ignored_result["clusters"][0]["status"])
            cluster_service.set_group_decision(run_id, cluster_id, "unignore")
            cluster_service.set_group_decision(run_id, cluster_id, "review")
            reviewed_result = cluster_service.get_result(job["job_id"])
            self.assertEqual("active", reviewed_result["clusters"][0]["status"])
            self.assertTrue(reviewed_result["clusters"][0]["reviewed"])

            explanation = cluster_service.get_group_explanation(run_id, cluster_id)
            self.assertTrue(explanation["edges"])
            self.assertTrue(explanation["edges"][0]["explanation"]["features"])
            self.assertNotIn("vector", str(explanation).lower())

            tag_result = cluster_service.tag_group(run_id, cluster_id, mode="append", tags=["Review"])
            self.assertEqual("completed", tag_result["status"])
            tagged = service.require_conn().execute("SELECT tag FROM asset_tags ORDER BY tag").fetchall()
            self.assertEqual(["review", "review"], [row["tag"] for row in tagged])

            save_result = cluster_service.save_group_collection(
                run_id,
                cluster_id,
                mode="create",
                collection_name="API similar photos",
            )
            self.assertEqual("completed", save_result["status"])
            saved_result = cluster_service.get_result(job["job_id"])
            self.assertEqual("saved", saved_result["clusters"][0]["status"])
            self.assertTrue(saved_result["clusters"][0]["collection_id"])

    def test_cluster_group_pagination_and_missing_cluster_are_guarded(self) -> None:
        with temporary_directory() as base_text:
            from pathlib import Path

            base = Path(base_text)
            store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), store)
            service.unlock()
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "a.jpg", (240, 20, 20))
            write_synthetic_jpeg(root / "b.jpg", (235, 25, 25))
            write_synthetic_jpeg(root / "c.jpg", (20, 20, 240))
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"], include_jpegs=True)
            _add_vectors(
                service,
                store,
                {
                    "a": [1.0, 0.0, 0.0],
                    "b": [0.99, 0.1, 0.0],
                    "c": [0.0, 1.0, 0.0],
                },
            )

            cluster_service = service.image_cluster_api_service()
            job = cluster_service.create_job({"root_id": library_root["root_id"]}, lambda _name, func: func())
            result = cluster_service.get_result(job["job_id"])
            cluster_id = result["clusters"][0]["cluster_id"]

            first_page = cluster_service.get_group_page(job["job_id"], cluster_id, page=1, page_size=1)
            second_page = cluster_service.get_group_page(job["job_id"], cluster_id, page=2, page_size=1)
            empty_page = cluster_service.get_group_page(job["job_id"], cluster_id, page=99, page_size=1)
            self.assertEqual(2, first_page["total"])
            self.assertEqual(1, len(first_page["nodes"]))
            self.assertEqual(1, len(second_page["nodes"]))
            self.assertEqual([], empty_page["nodes"])
            self.assertNotEqual(
                first_page["nodes"][0]["asset"]["asset_id"],
                second_page["nodes"][0]["asset"]["asset_id"],
            )
            with self.assertRaises(NotFoundError):
                cluster_service.get_group_page(job["job_id"], "missing-cluster", page=1, page_size=1)

    def test_missing_cluster_result_file_falls_back_to_persisted_run(self) -> None:
        with temporary_directory() as base_text:
            from pathlib import Path

            base = Path(base_text)
            store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), store)
            service.unlock()
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "a.jpg", (240, 20, 20))
            write_synthetic_jpeg(root / "b.jpg", (235, 25, 25))
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"], include_jpegs=True)
            _add_vectors(
                service,
                store,
                {
                    "a": [1.0, 0.0],
                    "b": [0.99, 0.1],
                },
            )

            cluster_service = service.image_cluster_api_service()
            job = cluster_service.create_job({"root_id": library_root["root_id"]}, lambda _name, func: func())
            image_cluster_result_path(service.settings.temp_dir, job["job_id"]).unlink()

            result = cluster_service.get_result(job["job_id"])

            self.assertEqual("completed", result["job"]["status"])
            self.assertTrue(result["run_id"])
            self.assertEqual(1, result["cluster_count"])
            self.assertEqual(1, len(result["clusters"]))

    def test_missing_cluster_job_error_is_chinese(self) -> None:
        with temporary_directory() as base_text:
            from pathlib import Path

            base = Path(base_text)
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()

            with self.assertRaisesRegex(RuntimeError, "聚类任务不存在"):
                service.image_cluster_api_service().get_result("missing-job")

    def test_saved_view_cluster_result_uses_saved_view_name(self) -> None:
        with temporary_directory() as base_text:
            from pathlib import Path

            base = Path(base_text)
            store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), store)
            service.unlock()
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "a.jpg", (240, 20, 20))
            write_synthetic_jpeg(root / "b.jpg", (235, 25, 25))
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"], include_jpegs=True)
            _add_vectors(
                service,
                store,
                {
                    "a": [1.0, 0.0],
                    "b": [0.99, 0.1],
                },
            )
            view = create_saved_view(
                service.require_conn(),
                name="近期待分组",
                query_json={"file_format_include": ["jpg"]},
                sort_by="filename",
                sort_dir="asc",
            )
            service.require_conn().commit()

            cluster_service = service.image_cluster_api_service()
            job = cluster_service.create_job(
                {"root_id": library_root["root_id"], "saved_view_id": view["saved_view_id"]},
                lambda _name, func: func(),
            )
            result = cluster_service.get_result(job["job_id"])

            self.assertEqual("保存视图：近期待分组", result["scope_label"])

    def test_search_scope_label_counts_filtered_images(self) -> None:
        with temporary_directory() as base_text:
            from pathlib import Path

            base = Path(base_text)
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "a.jpg", (240, 20, 20))
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"], include_jpegs=True)
            conn = service.require_conn()
            image_id = conn.execute("SELECT asset_id FROM assets WHERE media_type='image'").fetchone()["asset_id"]
            conn.execute(
                """
                INSERT INTO assets(
                  asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
                  file_format, media_type, scan_status, file_status, content_signature
                )
                VALUES ('video-1', ?, 'clip.mp4', 'hash-video-1', 100, 1,
                        'mp4', 'video', 'indexed', 'online', 'sig-video-1')
                """,
                (library_root["root_id"],),
            )
            conn.commit()

            cluster_service = service.image_cluster_api_service()
            job = cluster_service.create_job(
                {"root_id": library_root["root_id"], "asset_ids": [image_id, "video-1"]},
                lambda _name, func: func(),
            )
            result = cluster_service.get_result(job["job_id"])

            self.assertEqual("当前搜索结果：1 张图片", result["scope_label"])
            self.assertEqual(1, result["total_images"])

    def test_same_scope_active_job_reuses_existing_and_different_scope_conflicts(self) -> None:
        with temporary_directory() as base_text:
            from pathlib import Path

            base = Path(base_text)
            store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), store)
            service.unlock()
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "a.jpg", (240, 20, 20))
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"], include_jpegs=True)
            cluster_service = service.image_cluster_api_service()
            first = cluster_service.create_job({"root_id": library_root["root_id"]}, lambda _name, _func: None)
            second = cluster_service.create_job({"root_id": library_root["root_id"]}, lambda _name, _func: None)
            conn = service.require_conn()

            self.assertEqual(first["job_id"], second["job_id"])
            self.assertEqual("created", first["status"])
            self.assertEqual("created", second["status"])
            self.assertEqual(0, first["progress"]["processed"])
            self.assertEqual(1, first["progress"]["total"])
            self.assertFalse(conn.in_transaction)
            with self.assertRaises(ImageClusterConflictError):
                cluster_service.create_job(
                    {"root_id": library_root["root_id"], "tightness": "loose"},
                    lambda _name, _func: None,
                )
            self.assertFalse(conn.in_transaction)
            persisted = connect_database(service.settings.db_path)
            try:
                persisted_job = persisted.execute(
                    "SELECT status FROM jobs WHERE job_id=?",
                    (first["job_id"],),
                ).fetchone()
            finally:
                persisted.close()
            self.assertIsNotNone(persisted_job)

    def test_openapi_contains_image_cluster_routes_and_locked_api_returns_423(self) -> None:
        openapi = app.openapi()
        self.assertIn("/api/image-clusters/jobs", openapi["paths"])
        self.assertIn("/api/image-clusters/jobs/{job_id}", openapi["paths"])
        self.assertIn("/api/image-clusters/jobs/{job_id}/clusters/{cluster_id}", openapi["paths"])
        self.assertIn("/api/image-clusters/jobs/{job_id}/singletons", openapi["paths"])
        response_expectations = {
            ("post", "/api/image-clusters/jobs"): "ImageClusterJobResponse",
            ("get", "/api/image-clusters/jobs/{job_id}"): "ImageClusterResultResponse",
            ("get", "/api/image-clusters/jobs/{job_id}/clusters/{cluster_id}"): "ImageClusterGroupPageResponse",
            ("get", "/api/image-clusters/jobs/{job_id}/singletons"): "ImageClusterGroupPageResponse",
        }
        for (method, path), schema_name in response_expectations.items():
            schema = openapi["paths"][path][method]["responses"]["200"]["content"]["application/json"]["schema"]
            self.assertTrue(_contains_schema_ref(schema, schema_name), schema)
        self.assertNotIn("/api/embeddings", openapi["paths"])

        client = TestClient(app)
        response = client.post("/api/image-clusters/jobs", json={"root_id": "missing-root"})
        self.assertEqual(423, response.status_code)


if __name__ == "__main__":
    unittest.main()
