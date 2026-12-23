from __future__ import annotations

import sys
import sqlite3
import threading
from types import SimpleNamespace
from unittest.mock import patch

from tests.scanner_fixtures import *
from backend.app.infrastructure.dinov2 import DinoV2LocalEmbedder
from backend.app.infrastructure.image_embedding_router import ImageEmbeddingTarget
from backend.app.infrastructure.sqlite.transactions import transaction


class ScannerEmbeddingSearchTest(unittest.TestCase):
    def test_embedding_worker_owns_a_dedicated_connection(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            main_conn = service.require_conn()
            entered = threading.Event()
            release = threading.Event()
            worker_connections = []
            errors: list[BaseException] = []

            def fake_backfill(worker_conn, _context, **_kwargs):
                worker_connections.append(worker_conn)
                entered.set()
                if not release.wait(2.0):
                    raise RuntimeError("embedding test timed out")
                worker_conn.execute("SELECT 1").fetchone()
                return {"root_id": library_root["root_id"], "status": "completed"}

            def run_worker() -> None:
                try:
                    service.backfill_embeddings(library_root["root_id"])
                except BaseException as exc:
                    errors.append(exc)

            with patch(
                "backend.app.import_service.backfill_missing_embeddings_with_context",
                side_effect=fake_backfill,
            ):
                worker = threading.Thread(target=run_worker)
                worker.start()
                self.assertTrue(entered.wait(2.0))
                self.assertIsNot(main_conn, worker_connections[0])
                with transaction(main_conn, mode="IMMEDIATE"):
                    main_conn.execute(
                        "UPDATE library_roots SET display_name='main transaction' WHERE root_id=?",
                        (library_root["root_id"],),
                    )
                release.set()
                worker.join(timeout=3.0)

            self.assertFalse(worker.is_alive())
            self.assertEqual([], errors)
            self.assertFalse(main_conn.in_transaction)
            with self.assertRaises(sqlite3.ProgrammingError):
                worker_connections[0].execute("SELECT 1")

    def test_asset_segment_embedding_ids_are_distinct_and_qdrant_uses_embedding_id(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "A001.jpg", (180, 40, 30))

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])

            conn = service.require_conn()
            asset = conn.execute("SELECT * FROM assets").fetchone()
            segment = conn.execute("SELECT * FROM segments").fetchone()
            embedding = conn.execute("SELECT * FROM embeddings").fetchone()
            scan_items = conn.execute("SELECT COUNT(*) AS count FROM job_items WHERE stage='scan'").fetchone()["count"]

            self.assertIsNotNone(asset)
            self.assertIsNotNone(segment)
            self.assertIsNotNone(embedding)
            self.assertEqual(1, scan_items)
            self.assertNotEqual(asset["asset_id"], segment["segment_id"])
            self.assertNotEqual(asset["asset_id"], embedding["embedding_id"])
            self.assertEqual({embedding["embedding_id"]}, vector_store.point_ids("image_embeddings_v1"))

            payload = vector_store.payload_for("image_embeddings_v1", embedding["embedding_id"])
            self.assertEqual(
                {
                    "asset_id": asset["asset_id"],
                    "segment_id": segment["segment_id"],
                    "model_id": "local_deterministic_image_v1",
                    "media_type": "image",
                    "segment_type": "image_primary",
                    "created_at": payload["created_at"],
                },
                payload,
            )
            self.assertNotIn("root_path", payload)
            self.assertNotIn("relative_path", payload)

    def test_reindexing_with_a_new_model_creates_a_new_embedding_without_replacing_asset(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "A002.jpg", (20, 90, 140))

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])

            conn = service.require_conn()
            first_asset_id = conn.execute("SELECT asset_id FROM assets").fetchone()["asset_id"]
            first_embedding_id = conn.execute("SELECT embedding_id FROM embeddings").fetchone()["embedding_id"]

            service.embedder = DeterministicLocalEmbedder("local_deterministic_image_v2", 32)
            service.backfill_embeddings(library_root["root_id"])

            asset_ids = {row["asset_id"] for row in conn.execute("SELECT asset_id FROM assets").fetchall()}
            embedding_ids = {row["embedding_id"] for row in conn.execute("SELECT embedding_id FROM embeddings").fetchall()}
            model_ids = {row["model_id"] for row in conn.execute("SELECT model_id FROM embeddings").fetchall()}

            self.assertEqual({first_asset_id}, asset_ids)
            self.assertEqual(2, len(embedding_ids))
            self.assertIn(first_embedding_id, embedding_ids)
            self.assertEqual({"local_deterministic_image_v1", "local_deterministic_image_v2"}, model_ids)

    def test_single_embedding_failure_does_not_fail_entire_scan_job(self) -> None:
        class PartlyFailingEmbedder(DeterministicLocalEmbedder):
            batch_size = 2

            def embed_files_batch(self, items):
                if any(path.name == "bad.jpg" for path, _signature in items):
                    raise RuntimeError("synthetic embedding failure")
                return super().embed_files_batch(items)

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "good.jpg", (10, 20, 30))
            write_synthetic_jpeg(root / "bad.jpg", (30, 20, 10))

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.embedder = PartlyFailingEmbedder("local_deterministic_image_v1", 32)
            service.unlock()
            library_root = service.add_root(str(root))
            scan_job = service.scan_root(library_root["root_id"])
            job = service.backfill_embeddings(library_root["root_id"])

            self.assertEqual("completed", scan_job["status"])
            self.assertEqual("completed_with_errors", job["status"])
            self.assertEqual(1, job["failed_files"])
            conn = service.require_conn()
            rows = conn.execute("SELECT relative_path, scan_status FROM assets ORDER BY relative_path").fetchall()
            self.assertEqual([("bad.jpg", "failed"), ("good.jpg", "indexed")], [(row["relative_path"], row["scan_status"]) for row in rows])
            self.assertEqual(1, len(vector_store.point_ids("image_embeddings_v1")))

    def test_embedding_preload_failure_marks_job_failed_before_processing_items(self) -> None:
        class FailingPreloadEmbedder(DeterministicLocalEmbedder):
            def preload(self) -> None:
                raise RuntimeError("OpenCLIP model weights are missing from cache")

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "one.jpg", (10, 20, 30))
            write_synthetic_jpeg(root / "two.jpg", (30, 20, 10))

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.embedder = FailingPreloadEmbedder("local_deterministic_image_v1", 32)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            job = service.backfill_embeddings(library_root["root_id"])

            self.assertEqual("failed", job["status"])
            self.assertEqual(2, job["processed_files"])
            self.assertEqual(2, job["failed_files"])
            self.assertIn("download-openclip.ps1", job["error_message"])
            conn = service.require_conn()
            item_rows = conn.execute("SELECT status, error_message FROM job_items WHERE job_id=? ORDER BY relative_path", (job["job_id"],)).fetchall()
            self.assertEqual(["failed", "failed"], [row["status"] for row in item_rows])
            self.assertTrue(all("download-openclip.ps1" in row["error_message"] for row in item_rows))
            asset_statuses = {row["scan_status"] for row in conn.execute("SELECT scan_status FROM assets").fetchall()}
            self.assertNotIn("failed", asset_statuses)
            self.assertEqual(set(), vector_store.point_ids("image_embeddings_v1"))

    def test_all_embedding_failures_mark_job_failed_not_completed_with_errors(self) -> None:
        class AlwaysFailingEmbedder(DeterministicLocalEmbedder):
            batch_size = 2

            def embed_files_batch(self, items):
                raise RuntimeError("synthetic all item failure")

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "one.jpg", (10, 20, 30))
            write_synthetic_jpeg(root / "two.jpg", (30, 20, 10))

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.embedder = AlwaysFailingEmbedder("local_deterministic_image_v1", 32)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            job = service.backfill_embeddings(library_root["root_id"])

            self.assertEqual("failed", job["status"])
            self.assertEqual(2, job["processed_files"])
            self.assertEqual(2, job["failed_files"])
            self.assertEqual(0, job["updated_assets"])
            self.assertIn("All embedding items failed", job["error_message"])

    def test_vector_search_scores_are_json_serializable(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "score.jpg", (40, 70, 90))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])

            results = service.search_text("score", 1, min_score=-1.0)

            self.assertEqual(1, len(results))
            self.assertIsInstance(results[0]["score"], float)
            json.dumps(results)

    def test_vector_search_is_scoped_to_selected_folder_with_children(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            (root / "A" / "sub").mkdir(parents=True)
            (root / "B").mkdir(parents=True)
            write_synthetic_jpeg(root / "A" / "one.jpg", (40, 70, 90))
            write_synthetic_jpeg(root / "A" / "sub" / "two.jpg", (70, 90, 40))
            write_synthetic_jpeg(root / "B" / "three.jpg", (90, 40, 70))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])

            results = service.search_text(
                "folder scope",
                10,
                min_score=-1.0,
                media_types=["image"],
                root_id=library_root["root_id"],
                folder_path="A",
            )

            self.assertEqual({"A/one.jpg", "A/sub/two.jpg"}, {asset["relative_path"] for asset in results})

    def test_backfill_embeddings_adds_missing_current_model_only(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "one.jpg", (40, 70, 90))
            write_synthetic_jpeg(root / "two.jpg", (90, 70, 40))

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])

            service.embedder = DeterministicLocalEmbedder("local_deterministic_image_v2", 32)
            job = service.backfill_embeddings(library_root["root_id"])
            coverage = service.embedding_coverage()

            self.assertEqual("completed", job["status"])
            self.assertEqual(2, job["updated_assets"])
            self.assertEqual(2, coverage["indexed_images"])
            self.assertEqual(2, coverage["total_images"])
            conn = service.require_conn()
            model_ids = {row["model_id"] for row in conn.execute("SELECT model_id FROM embeddings")}
            self.assertEqual({"local_deterministic_image_v1", "local_deterministic_image_v2"}, model_ids)

    def test_backfill_embeddings_generates_all_image_embedding_targets(self) -> None:
        class MultiTargetEmbedder:
            def __init__(self) -> None:
                self.primary = DeterministicLocalEmbedder("local_deterministic_image_v1", 32)
                self.secondary = DeterministicLocalEmbedder("dinov2_vitb14_facebook_dinov2_base", 8)
                self.model_id = self.primary.model_id
                self.dim = self.primary.dim
                self.batch_size = 2

            def embed_files_batch(self, items):
                return self.primary.embed_files_batch(items)

            def embed_text(self, text: str):
                return self.primary.embed_text(text)

            def preload(self) -> None:
                self.primary.preload()
                self.secondary.preload()

            def release(self) -> None:
                self.primary.release()
                self.secondary.release()

            def image_embedding_targets(self, *, default_collection: str, default_dim: int):
                return [
                    ImageEmbeddingTarget(self.primary, self.primary.model_id, default_collection, default_dim),
                    ImageEmbeddingTarget(self.secondary, self.secondary.model_id, "image_dinov2_vitb14_v1", 8),
                ]

            def image_embedding_embedder(self, model_id: str, qdrant_collection: str):
                for target in self.image_embedding_targets(default_collection="image_embeddings_v1", default_dim=32):
                    if target.model_id == model_id and target.qdrant_collection == qdrant_collection:
                        return target.embedder
                raise KeyError(model_id)

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "multi.jpg", (40, 70, 90))

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.embedder = MultiTargetEmbedder()
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            job = service.backfill_embeddings(library_root["root_id"])

            self.assertEqual("completed", job["status"])
            self.assertEqual(2, job["updated_assets"])
            conn = service.require_conn()
            rows = conn.execute("SELECT model_id, qdrant_collection, vector_dim FROM embeddings ORDER BY model_id").fetchall()
            self.assertEqual(
                [
                    ("dinov2_vitb14_facebook_dinov2_base", "image_dinov2_vitb14_v1", 8),
                    ("local_deterministic_image_v1", "image_embeddings_v1", 32),
                ],
                [(row["model_id"], row["qdrant_collection"], row["vector_dim"]) for row in rows],
            )
            self.assertEqual(1, len(vector_store.point_ids("image_embeddings_v1")))
            self.assertEqual(1, len(vector_store.point_ids("image_dinov2_vitb14_v1")))

    def test_dinov2_preload_reports_missing_offline_cache(self) -> None:
        class FailingLoader:
            @staticmethod
            def from_pretrained(*_args, **_kwargs):
                raise RuntimeError("cache miss")

        fake_transformers = SimpleNamespace(AutoImageProcessor=FailingLoader, AutoModel=FailingLoader)
        fake_torch = SimpleNamespace(
            cuda=SimpleNamespace(is_available=lambda: False),
            device=lambda name: SimpleNamespace(type=name),
        )
        with temporary_directory() as temp_dir:
            embedder = DinoV2LocalEmbedder(
                model_id="dinov2_vitb14_facebook_dinov2_base",
                dim=768,
                model_name="facebook/dinov2-base",
                cache_dir=Path(temp_dir),
                offline=True,
                auto_download=False,
            )
            with patch.dict(sys.modules, {"torch": fake_torch, "transformers": fake_transformers}):
                with self.assertRaisesRegex(RuntimeError, "DINOv2 model cache is unavailable"):
                    embedder.preload()

    def test_embedding_coverage_follows_asset_filters(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "filtered.jpg", (40, 70, 90))
            Image.new("RGB", (96, 64), (90, 70, 40)).save(root / "filtered.png", format="PNG")

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])

            jpg_coverage = service.embedding_coverage(root_id=library_root["root_id"], file_format_include=["jpg"])
            png_coverage = service.embedding_coverage(root_id=library_root["root_id"], file_format_include=["png"])

            self.assertEqual(1, jpg_coverage["total_images"])
            self.assertEqual(1, jpg_coverage["indexed_images"])
            self.assertEqual(1, png_coverage["total_images"])
            self.assertEqual(1, png_coverage["indexed_images"])

    def test_embedding_coverage_verifies_qdrant_points_before_counting(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "one.jpg", (40, 70, 90))

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])

            conn = service.require_conn()
            embedding_id = conn.execute("SELECT embedding_id FROM embeddings").fetchone()["embedding_id"]
            self.assertEqual(1, service.embedding_coverage()["indexed_images"])

            vector_store.delete_embedding("image_embeddings_v1", embedding_id)
            coverage = service.embedding_coverage()
            status = conn.execute("SELECT status FROM embeddings WHERE embedding_id=?", (embedding_id,)).fetchone()["status"]

            self.assertEqual(1, coverage["indexed_images"])
            self.assertEqual("active", status)

            coverage = service.embedding_coverage(verify=True)
            status = conn.execute("SELECT status FROM embeddings WHERE embedding_id=?", (embedding_id,)).fetchone()["status"]

            self.assertEqual(0, coverage["indexed_images"])
            self.assertEqual(1, coverage["missing_images"])
            self.assertEqual("missing_vector", status)

    def test_embedder_is_released_after_embedding_work_but_kept_warm_for_text_search(self) -> None:
        class ReleasableEmbedder(DeterministicLocalEmbedder):
            def __init__(self):
                super().__init__("local_deterministic_image_v1", 32)
                self.release_count = 0
                self.preload_count = 0

            def release(self) -> None:
                self.release_count += 1

            def preload(self) -> None:
                self.preload_count += 1

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "release.jpg", (20, 40, 60))

            embedder = ReleasableEmbedder()
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.embedder = embedder
            service.unlock()
            library_root = service.add_root(str(root))

            service.preload_embedder()
            self.assertEqual(1, embedder.preload_count)

            service.scan_root(library_root["root_id"])
            self.assertEqual(1, embedder.release_count)

            service.search_text("release", 1, min_score=-1.0)
            self.assertEqual(1, embedder.release_count)

    def test_search_text_applies_min_score_threshold(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "threshold.jpg", (20, 30, 40))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])

            self.assertEqual([], service.search_text("anything", 10, min_score=2.0))

    def test_openclip_text_query_uses_photo_prompts(self) -> None:
        prompts = _text_prompts("  man  ")

        self.assertIn("man", prompts)
        self.assertIn("a photo of man", prompts)
        self.assertIn("an image containing man", prompts)

    def test_openclip_embedder_perf_knobs_are_configurable(self) -> None:
        with temporary_directory() as temp_dir:
            embedder = OpenClipLocalEmbedder(
                model_id="openclip_test",
                dim=1280,
                model_name="ViT-bigG-14",
                pretrained="laion2b_s39b_b160k",
                cache_dir=Path(temp_dir),
                device="cuda",
                batch_size=16,
                preprocess_workers=6,
                use_autocast=False,
            )

            self.assertEqual(16, embedder.batch_size)
            self.assertEqual(6, embedder.preprocess_workers)
            self.assertFalse(embedder.use_autocast)

    def test_openclip_preload_auto_downloads_without_import_time_offline_mode(self) -> None:
        class FakeModel:
            embed_dim = 1280

            def eval(self) -> None:
                return None

        calls: list[str | None] = []

        def create_model_and_transforms(*_args, **_kwargs):
            calls.append(os.environ.get("HF_HUB_OFFLINE"))
            if len(calls) == 1:
                raise RuntimeError("cache miss")
            return FakeModel(), None, object()

        fake_open_clip = SimpleNamespace(
            create_model_and_transforms=create_model_and_transforms,
            get_tokenizer=lambda _name: lambda prompts: prompts,
        )
        fake_torch = SimpleNamespace(
            cuda=SimpleNamespace(is_available=lambda: False),
            device=lambda name: SimpleNamespace(type=name),
        )
        with temporary_directory() as temp_dir:
            with patch.dict(sys.modules, {"open_clip": fake_open_clip, "torch": fake_torch}):
                embedder = OpenClipLocalEmbedder(
                    model_id="openclip_test",
                    dim=1280,
                    model_name="ViT-bigG-14",
                    pretrained="laion2b_s39b_b160k",
                    cache_dir=Path(temp_dir),
                    offline=True,
                    auto_download=True,
                )

                embedder.preload()

        self.assertEqual(["0", "0"], calls)


if __name__ == "__main__":
    unittest.main()
