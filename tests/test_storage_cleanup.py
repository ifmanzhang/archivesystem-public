from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
import threading
import time
import unittest
from unittest.mock import patch

from PIL import Image

from backend.app.core.config import Settings
from backend.app.core.ids import new_id
from backend.app.core.security import path_hash
from backend.app.infrastructure.sqlite.database import connect_database
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.domains.storage.storage_maintenance import compact_job_history
from backend.app.service import ArchiveService
from backend.app.infrastructure.vector_store import InMemoryVectorStore
from tests.scanner_fixtures import make_archive_service, temporary_directory as managed_temporary_directory


@contextmanager
def temporary_directory():
    with managed_temporary_directory() as path:
        yield Path(path)


def make_settings(app_data: Path) -> Settings:
    return Settings(
        app_data=app_data,
        qdrant_url="memory://qdrant",
        qdrant_collection="image_embeddings_v1",
        embedding_dim=32,
        model_id="local_deterministic_image_v1",
        bind_host="127.0.0.1",
        bind_port=8000,
        frontend_dist=app_data.parent / "frontend" / "dist",
    )


def write_jpeg(path: Path, color: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (96, 64), color).save(path, format="JPEG")


def artifact_path(service: ArchiveService, row) -> Path:
    return service.settings.derived_dir / (row["artifact_path"] or row["relative_path"])


class FailingDeleteVectorStore(InMemoryVectorStore):
    def delete_embeddings(self, collection: str, embedding_ids: list[str]) -> None:
        raise RuntimeError("qdrant unavailable")


class StorageCleanupTest(unittest.TestCase):
    def test_cleanup_plan_creation_rolls_back_when_response_build_fails(self) -> None:
        with temporary_directory() as base:
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            conn = service.require_conn()

            with patch(
                "backend.app.domains.storage.storage_cleanup.cleanup_plan_response",
                side_effect=RuntimeError("response failed"),
            ):
                with self.assertRaisesRegex(RuntimeError, "response failed"):
                    service.create_cleanup_plan(root_id=None, folder_path="", types=["thumbnails"])

            self.assertEqual(0, conn.execute("SELECT COUNT(*) AS count FROM cleanup_plans").fetchone()["count"])
            self.assertFalse(conn.in_transaction)

    def test_cleanup_sql_failure_discards_partial_work_and_persists_failure(self) -> None:
        with temporary_directory() as base:
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            root = base / "library"
            root.mkdir()
            library_root = service.add_root(str(root))
            conn = service.require_conn()
            original_name = conn.execute(
                "SELECT display_name FROM library_roots WHERE root_id=?",
                (library_root["root_id"],),
            ).fetchone()["display_name"]
            plan = service.create_cleanup_plan(root_id=library_root["root_id"], folder_path="", types=["thumbnails"])

            def fail_after_partial_sql(**kwargs):
                kwargs["conn"].execute(
                    "UPDATE library_roots SET display_name='partial cleanup write' WHERE root_id=?",
                    (library_root["root_id"],),
                )
                raise RuntimeError("cleanup SQL failed")

            with patch(
                "backend.app.domains.storage.storage_cleanup.execute_cleanup_payload",
                side_effect=fail_after_partial_sql,
            ):
                with self.assertRaisesRegex(RuntimeError, "cleanup SQL failed"):
                    service.execute_cleanup_plan(plan["plan_id"], plan["plan_hash"])

            self.assertFalse(conn.in_transaction)
            persisted = connect_database(service.settings.db_path)
            try:
                persisted_root = persisted.execute(
                    "SELECT display_name FROM library_roots WHERE root_id=?",
                    (library_root["root_id"],),
                ).fetchone()
                persisted_plan = persisted.execute(
                    "SELECT status, error_message FROM cleanup_plans WHERE plan_id=?",
                    (plan["plan_id"],),
                ).fetchone()
                persisted_audit = persisted.execute(
                    "SELECT status, error_message FROM cleanup_audit WHERE plan_id=?",
                    (plan["plan_id"],),
                ).fetchone()
            finally:
                persisted.close()
            self.assertEqual(original_name, persisted_root["display_name"])
            self.assertEqual("failed", persisted_plan["status"])
            self.assertIn("cleanup SQL failed", persisted_plan["error_message"])
            self.assertEqual("failed", persisted_audit["status"])

    def test_new_roots_use_central_derived_data_and_cleanup_plan_is_dry_run(self) -> None:
        with temporary_directory() as base:
            root = base / "library"
            root.mkdir()
            original = root / "photo.jpg"
            write_jpeg(original, (20, 40, 60))

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_thumbnails(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])

            conn = service.require_conn()
            artifact = conn.execute("SELECT * FROM derived_artifacts").fetchone()
            self.assertEqual("thumbnail", artifact["artifact_type"])
            self.assertTrue(str(artifact["artifact_path"]).startswith("thumbnails/asset_"))
            self.assertTrue(artifact_path(service, artifact).exists())
            self.assertFalse((root / ".archivesystem").exists())
            summary = service.storage_summary(root_id=library_root["root_id"], folder_path="")
            self.assertEqual(1, summary["artifacts"]["thumbnails"]["files"])
            self.assertEqual(1, summary["embeddings"]["points"])

            plan = service.create_cleanup_plan(root_id=library_root["root_id"], folder_path="", types=["thumbnails"])
            self.assertEqual(1, plan["artifact_files"])
            self.assertEqual("thumbnails", plan["matched_types"][0]["type"])
            self.assertEqual(library_root["root_id"], plan["matched_groups"][0]["root_id"])
            self.assertEqual("缩略图", plan["matched_groups"][0]["type_label"])
            self.assertEqual("photo.jpg", plan["matched_groups"][0]["asset_path"])
            self.assertIn("photo.jpg", plan["matched_groups"][0]["sample_asset_paths"])
            self.assertIn("不会删除原始素材文件。", plan["safety_notes"])
            self.assertTrue(artifact_path(service, artifact).exists())
            self.assertEqual(1, conn.execute("SELECT COUNT(*) AS count FROM derived_artifacts").fetchone()["count"])

            unlink_transaction_states: list[bool] = []
            original_unlink = Path.unlink

            def checked_unlink(path: Path, *args, **kwargs):
                unlink_transaction_states.append(conn.in_transaction)
                return original_unlink(path, *args, **kwargs)

            with patch.object(Path, "unlink", autospec=True, side_effect=checked_unlink):
                result = service.execute_cleanup_plan(plan["plan_id"], plan["plan_hash"])

            self.assertEqual("completed", result["status"])
            self.assertTrue(unlink_transaction_states)
            self.assertFalse(any(unlink_transaction_states))
            self.assertFalse(artifact_path(service, artifact).exists())
            self.assertTrue(original.exists())
            self.assertEqual(0, conn.execute("SELECT COUNT(*) AS count FROM derived_artifacts").fetchone()["count"])
            self.assertEqual(1, conn.execute("SELECT COUNT(*) AS count FROM embeddings").fetchone()["count"])
            with self.assertRaises(ValueError):
                service.execute_cleanup_plan(plan["plan_id"], plan["plan_hash"])

    def test_folder_cleanup_uses_path_boundaries(self) -> None:
        with temporary_directory() as base:
            root = base / "library"
            write_jpeg(root / "A" / "B" / "one.jpg", (20, 40, 60))
            write_jpeg(root / "A" / "B2" / "two.jpg", (60, 40, 20))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_thumbnails(library_root["root_id"])

            plan = service.create_cleanup_plan(root_id=library_root["root_id"], folder_path="A/B", types=["thumbnails"])

            self.assertEqual(1, plan["matched_assets"])
            self.assertEqual(1, plan["artifact_files"])

    def test_adjusted_preview_is_first_class_cache_type(self) -> None:
        with temporary_directory() as base:
            root = base / "library"
            root.mkdir()
            original = root / "photo.jpg"
            write_jpeg(original, (20, 40, 60))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset_id = conn.execute("SELECT asset_id FROM assets").fetchone()["asset_id"]
            relative_path = f"adjusted_previews/asset_{asset_id}.jpg"
            adjusted = service.settings.derived_dir / relative_path
            write_jpeg(adjusted, (70, 80, 90))
            conn.execute(
                """
                INSERT INTO derived_artifacts(
                    artifact_id, asset_id, artifact_type, relative_path, artifact_path,
                    size_bytes, source_content_signature, cache_version
                )
                VALUES (?, ?, 'adjusted_full_preview', ?, ?, ?, ?, 'adjusted_preview_16bit_v5')
                """,
                (
                    f"{asset_id}:asset:adjusted_full_preview",
                    asset_id,
                    relative_path,
                    relative_path,
                    adjusted.stat().st_size,
                    conn.execute("SELECT content_signature FROM assets WHERE asset_id=?", (asset_id,)).fetchone()["content_signature"],
                ),
            )
            conn.commit()

            summary = service.storage_summary(root_id=library_root["root_id"], folder_path="")
            self.assertEqual(1, summary["artifacts"]["adjusted_previews"]["files"])

            plan = service.create_cleanup_plan(root_id=library_root["root_id"], folder_path="", types=["adjusted_previews"])
            self.assertEqual(1, plan["artifact_files"])
            self.assertEqual("adjusted_previews", plan["matched_types"][0]["type"])
            self.assertEqual("调整预览", plan["matched_types"][0]["label"])
            result = service.execute_cleanup_plan(plan["plan_id"], plan["plan_hash"])

            self.assertEqual("completed", result["status"])
            self.assertFalse(adjusted.exists())
            self.assertTrue(original.exists())

    def test_qdrant_delete_failure_keeps_sqlite_embedding_for_retry(self) -> None:
        with temporary_directory() as base:
            root = base / "library"
            root.mkdir()
            write_jpeg(root / "photo.jpg", (20, 40, 60))

            vector_store = FailingDeleteVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])

            conn = service.require_conn()
            embedding_id = conn.execute("SELECT embedding_id FROM embeddings").fetchone()["embedding_id"]
            plan = service.create_cleanup_plan(root_id=library_root["root_id"], folder_path="", types=["embeddings"])
            result = service.execute_cleanup_plan(plan["plan_id"], plan["plan_hash"])
            row = conn.execute("SELECT status FROM embeddings WHERE embedding_id=?", (embedding_id,)).fetchone()
            audit = conn.execute("SELECT status, counts_json, error_message FROM cleanup_audit WHERE audit_id=?", (result["audit_id"],)).fetchone()
            counts = json.loads(audit["counts_json"])
            failures = json.loads(audit["error_message"])

            self.assertEqual("failed", result["status"])
            self.assertEqual("delete_pending", row["status"])
            self.assertEqual({embedding_id}, vector_store.point_ids("image_embeddings_v1"))
            self.assertEqual("failed", audit["status"])
            self.assertEqual("embedding", failures[0]["kind"])
            self.assertEqual(1, len(counts["failures"]))
            self.assertFalse(conn.in_transaction)
            persisted = connect_database(service.settings.db_path)
            try:
                persisted_embedding = persisted.execute(
                    "SELECT status FROM embeddings WHERE embedding_id=?",
                    (embedding_id,),
                ).fetchone()
                persisted_plan = persisted.execute(
                    "SELECT status FROM cleanup_plans WHERE plan_id=?",
                    (plan["plan_id"],),
                ).fetchone()
                persisted_audit = persisted.execute(
                    "SELECT status FROM cleanup_audit WHERE audit_id=?",
                    (result["audit_id"],),
                ).fetchone()
            finally:
                persisted.close()
            self.assertEqual("delete_pending", persisted_embedding["status"])
            self.assertEqual("failed", persisted_plan["status"])
            self.assertEqual("failed", persisted_audit["status"])
            runtime_job = service.job_service().get_runtime_job(plan["plan_id"])
            summary = service.job_service().runtime_failure_summary(plan["plan_id"])
            self.assertEqual("storage_cleanup", runtime_job["job_kind"])
            self.assertEqual("failed", runtime_job["status"])
            self.assertEqual(1, summary["total_failed_items"])

    def test_cleanup_includes_removed_root_embedding_residue(self) -> None:
        with temporary_directory() as base:
            root = base / "library"
            root.mkdir()
            write_jpeg(root / "photo.jpg", (20, 40, 60))

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])

            conn = service.require_conn()
            embedding_id = conn.execute("SELECT embedding_id FROM embeddings").fetchone()["embedding_id"]
            service.remove_root(library_root["root_id"], purge_generated=False)

            summary = service.storage_summary(root_id=library_root["root_id"])
            self.assertEqual(1, summary["embeddings"]["points"])
            plan = service.create_cleanup_plan(root_id=library_root["root_id"], folder_path="", types=["embeddings"])
            self.assertEqual(1, plan["embedding_points"])
            result = service.execute_cleanup_plan(plan["plan_id"], plan["plan_hash"])

            self.assertEqual("completed", result["status"])
            self.assertEqual(0, conn.execute("SELECT COUNT(*) AS count FROM embeddings").fetchone()["count"])
            self.assertEqual(set(), vector_store.point_ids("image_embeddings_v1"))
            self.assertIsNone(vector_store.payload_for("image_embeddings_v1", embedding_id))
            self.assertFalse(conn.in_transaction)
            persisted = connect_database(service.settings.db_path)
            try:
                persisted_embedding = persisted.execute(
                    "SELECT 1 FROM embeddings WHERE embedding_id=?",
                    (embedding_id,),
                ).fetchone()
                persisted_plan = persisted.execute(
                    "SELECT status FROM cleanup_plans WHERE plan_id=?",
                    (plan["plan_id"],),
                ).fetchone()
                persisted_audit = persisted.execute(
                    "SELECT status FROM cleanup_audit WHERE audit_id=?",
                    (result["audit_id"],),
                ).fetchone()
            finally:
                persisted.close()
            self.assertIsNone(persisted_embedding)
            self.assertEqual("completed", persisted_plan["status"])
            self.assertEqual("completed", persisted_audit["status"])

    def test_job_history_cleanup_is_committed_before_success_is_returned(self) -> None:
        with temporary_directory() as base:
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            root = base / "library"
            root.mkdir()
            library_root = service.add_root(str(root))
            conn = service.require_conn()
            job_id = new_id()
            conn.execute(
                """
                INSERT INTO jobs(job_id, root_id, job_kind, status, phase, finished_at)
                VALUES (?, ?, 'thumbnail', 'completed', 'completed', CURRENT_TIMESTAMP)
                """,
                (job_id, library_root["root_id"]),
            )
            copy_job_id = new_id()
            plan_job_id = new_id()
            conn.execute(
                "INSERT INTO jobs(job_id, root_id, job_kind, status, phase, finished_at) VALUES (?, ?, 'copy_verify', 'completed', 'completed', CURRENT_TIMESTAMP)",
                (copy_job_id, library_root["root_id"]),
            )
            conn.execute(
                "INSERT INTO jobs(job_id, root_id, job_kind, status, phase, finished_at) VALUES (?, ?, 'diagnostic_action', 'completed', 'completed', CURRENT_TIMESTAMP)",
                (plan_job_id, library_root["root_id"]),
            )
            item_id = new_id()
            event_id = new_id()
            conn.execute(
                """
                INSERT INTO job_items(item_id, job_id, stage, status, relative_path)
                VALUES (?, ?, 'thumbnailing', 'succeeded', 'history.raw')
                """,
                (item_id, job_id),
            )
            conn.execute(
                "INSERT INTO job_events(event_id, job_id, item_id, event_type) VALUES (?, ?, ?, 'item_finished')",
                (event_id, job_id, item_id),
            )
            conn.commit()

            summary = service.storage_summary(root_id=library_root["root_id"])
            health = service.storage_health(root_id=library_root["root_id"])
            plan = service.create_cleanup_plan(root_id=library_root["root_id"], folder_path="", types=["scan_jobs"])
            self.assertEqual(3, summary["scan_jobs"]["historical"])
            self.assertEqual(1, health["job_items"]["total"])
            self.assertEqual(1, plan["scan_jobs"])
            result = service.execute_cleanup_plan(plan["plan_id"], plan["plan_hash"])

            self.assertEqual("completed", result["status"])
            self.assertFalse(conn.in_transaction)
            persisted = connect_database(service.settings.db_path)
            try:
                persisted_job = persisted.execute("SELECT 1 FROM jobs WHERE job_id=?", (job_id,)).fetchone()
                persisted_copy_job = persisted.execute("SELECT 1 FROM jobs WHERE job_id=?", (copy_job_id,)).fetchone()
                persisted_plan_job = persisted.execute("SELECT 1 FROM jobs WHERE job_id=?", (plan_job_id,)).fetchone()
                persisted_item = persisted.execute("SELECT 1 FROM job_items WHERE item_id=?", (item_id,)).fetchone()
                persisted_event = persisted.execute("SELECT 1 FROM job_events WHERE event_id=?", (event_id,)).fetchone()
                persisted_plan = persisted.execute(
                    "SELECT status FROM cleanup_plans WHERE plan_id=?",
                    (plan["plan_id"],),
                ).fetchone()
                persisted_audit = persisted.execute(
                    "SELECT status FROM cleanup_audit WHERE audit_id=?",
                    (result["audit_id"],),
                ).fetchone()
            finally:
                persisted.close()
            self.assertIsNone(persisted_job)
            self.assertIsNotNone(persisted_copy_job)
            self.assertIsNotNone(persisted_plan_job)
            self.assertIsNone(persisted_item)
            self.assertIsNone(persisted_event)
            self.assertEqual("completed", persisted_plan["status"])
            self.assertEqual("completed", persisted_audit["status"])

    def test_global_embedding_cleanup_removes_legacy_orphan_collection(self) -> None:
        with temporary_directory() as base:
            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            vector_store.ensure_collection("image_embeddings_v1", 32)
            vector_store.upsert_embedding("image_embeddings_v1", new_id(), [0.1] * 32, {"asset_id": "orphan"})

            plan = service.create_cleanup_plan(root_id=None, folder_path="", types=["embeddings"])
            result = service.execute_cleanup_plan(plan["plan_id"], plan["plan_hash"])

            self.assertEqual("completed", result["status"])
            self.assertEqual([], vector_store.list_collections())

    def test_storage_reconcile_reports_qdrant_sqlite_mismatch_without_mutating(self) -> None:
        with temporary_directory() as base:
            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            vector_store.ensure_collection("image_embeddings_v1", 32)
            vector_store.upsert_embedding("image_embeddings_v1", "orphan-point", [0.1] * 32, {"asset_id": "orphan"})

            before = service.require_conn().execute("SELECT COUNT(*) AS count FROM embeddings").fetchone()["count"]
            report = service.storage_reconcile(verify_vectors=True)
            after = service.require_conn().execute("SELECT COUNT(*) AS count FROM embeddings").fetchone()["count"]

            self.assertEqual(before, after)
            self.assertIn("image_embeddings_v1", report["qdrant_collections"])
            self.assertEqual(1, report["orphan_point_estimates"]["image_embeddings_v1"])

    def test_vector_store_can_scroll_vectors_for_local_snapshot(self) -> None:
        vector_store = InMemoryVectorStore()
        vector_store.ensure_collection("image_embeddings_v1", 2)
        vector_store.upsert_embedding("image_embeddings_v1", "b", [0.0, 1.0], {"asset_id": "asset-b"})
        vector_store.upsert_embedding("image_embeddings_v1", "a", [1.0, 0.0], {"asset_id": "asset-a"})

        first = vector_store.scroll_vectors("image_embeddings_v1", limit=1)
        second = vector_store.scroll_vectors("image_embeddings_v1", limit=1, offset=first.next_page_offset)

        self.assertEqual(["a"], [point["id"] for point in first.points])
        self.assertEqual([1.0, 0.0], first.points[0]["vector"])
        self.assertEqual("asset-b", second.points[0]["payload"]["asset_id"])
        self.assertIsNone(vector_store.scroll_vectors("image_embeddings_v1", limit=10, offset=2).next_page_offset)

    def test_storage_maintenance_compacts_old_job_items_and_only_orphan_proxy_cache(self) -> None:
        with temporary_directory() as base:
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            conn = service.require_conn()
            root = base / "library"
            root.mkdir()
            library_root = service.add_root(str(root))
            old_job = new_id()
            keep_job = new_id()
            conn.execute(
                "INSERT INTO jobs(job_id, root_id, job_kind, status, phase, created_at, finished_at) VALUES (?, ?, 'thumbnail', 'completed', 'completed', '2026-01-01 00:00:00', '2026-01-01 00:00:01')",
                (old_job, library_root["root_id"]),
            )
            conn.execute(
                "INSERT INTO jobs(job_id, root_id, job_kind, status, phase, created_at, finished_at) VALUES (?, ?, 'thumbnail', 'completed', 'completed', '2026-01-02 00:00:00', '2026-01-02 00:00:01')",
                (keep_job, library_root["root_id"]),
            )
            for index in range(3):
                conn.execute(
                    "INSERT INTO job_items(item_id, job_id, stage, status, relative_path) VALUES (?, ?, 'thumbnailing', 'succeeded', ?)",
                    (new_id(), old_job, f"old-{index}.jpg"),
                )
            conn.execute(
                "INSERT INTO job_items(item_id, job_id, stage, status, relative_path) VALUES (?, ?, 'thumbnailing', 'pending', 'keep.jpg')",
                (new_id(), keep_job),
            )
            current_asset_id = new_id()
            current_proxy_relative = f"video_proxies/asset_{current_asset_id}.mp4"
            current_proxy = service.settings.derived_dir / current_proxy_relative
            current_proxy.parent.mkdir(parents=True, exist_ok=True)
            current_proxy.write_bytes(b"current proxy")
            conn.execute(
                """
                INSERT INTO assets(
                    asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
                    file_format, media_type, content_signature
                ) VALUES (?, ?, 'video.mp4', ?, 10, 1, 'mp4', 'video', ?)
                """,
                (current_asset_id, library_root["root_id"], path_hash(root / "video.mp4"), current_asset_id),
            )
            conn.execute(
                """
                INSERT INTO derived_artifacts(
                    artifact_id, asset_id, artifact_type, relative_path, artifact_path, size_bytes
                ) VALUES (?, ?, 'video_proxy', ?, ?, ?)
                """,
                (f"{current_asset_id}:asset:video_proxy", current_asset_id, current_proxy_relative, current_proxy_relative, current_proxy.stat().st_size),
            )
            orphan_proxy = service.settings.derived_dir / "video_proxies" / "asset_orphan.mp4"
            orphan_proxy.write_bytes(b"orphan proxy")
            conn.commit()

            result = service.run_storage_maintenance(keep_recent_jobs=1, checkpoint=False)

            self.assertEqual(1, result["job_history"]["compacted_jobs"])
            self.assertEqual(3, result["job_history"]["deleted_old_items"])
            self.assertEqual(1, result["job_history"]["deleted_terminal_pending_items"])
            self.assertEqual(1, result["legacy_video_proxies"]["deleted_files"])
            self.assertFalse(orphan_proxy.exists())
            self.assertTrue(current_proxy.exists())

    def test_history_compaction_rolls_back_when_runtime_compaction_fails(self) -> None:
        with temporary_directory() as base:
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            root = base / "library"
            root.mkdir()
            library_root = service.add_root(str(root))
            conn = service.require_conn()
            old_job = new_id()
            recent_job = new_id()
            conn.execute(
                "INSERT INTO jobs(job_id, root_id, job_kind, status, phase, created_at, finished_at) VALUES (?, ?, 'thumbnail', 'completed', 'completed', '2020-01-01 00:00:00', '2020-01-01 00:00:01')",
                (old_job, library_root["root_id"]),
            )
            conn.execute(
                "INSERT INTO jobs(job_id, root_id, job_kind, status, phase, created_at, finished_at) VALUES (?, ?, 'thumbnail', 'completed', 'completed', '2020-01-02 00:00:00', '2020-01-02 00:00:01')",
                (recent_job, library_root["root_id"]),
            )
            item_id = new_id()
            conn.execute(
                "INSERT INTO job_items(item_id, job_id, stage, status, relative_path) VALUES (?, ?, 'thumbnailing', 'succeeded', 'old.jpg')",
                (item_id, old_job),
            )
            conn.commit()

            original = JobRuntimeService.compact_items_for_jobs

            def compact_then_fail(runtime: JobRuntimeService, job_ids) -> int:
                original(runtime, job_ids)
                raise RuntimeError("runtime compact failed")

            with patch.object(JobRuntimeService, "compact_items_for_jobs", new=compact_then_fail):
                with self.assertRaisesRegex(RuntimeError, "runtime compact failed"):
                    compact_job_history(conn, keep_recent_jobs=1)

            self.assertFalse(conn.in_transaction)
            persisted = connect_database(service.settings.db_path)
            try:
                persisted_item = persisted.execute(
                    "SELECT 1 FROM job_items WHERE item_id=?",
                    (item_id,),
                ).fetchone()
            finally:
                persisted.close()
            self.assertIsNotNone(persisted_item)

    def test_storage_maintenance_serializes_shared_connection_access(self) -> None:
        with temporary_directory() as base:
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            started = threading.Event()
            finished = threading.Event()
            errors: list[BaseException] = []

            def maintain() -> None:
                started.set()
                try:
                    service.run_storage_maintenance(
                        checkpoint=False,
                        cleanup_temp_video_proxies=False,
                        cleanup_legacy_video_proxies=False,
                    )
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    finished.set()

            service._lock.acquire()
            worker = threading.Thread(target=maintain)
            try:
                worker.start()
                self.assertTrue(started.wait(1.0))
                self.assertFalse(finished.wait(0.05))
            finally:
                service._lock.release()
            self.assertTrue(finished.wait(2.0))
            worker.join(timeout=2.0)
            self.assertEqual([], errors)
            self.assertFalse(service.require_conn().in_transaction)

    def test_embedding_status_batches_roll_back_together_when_restore_update_fails(self) -> None:
        with temporary_directory() as base:
            root = base / "library"
            write_jpeg(root / "a.jpg", (20, 30, 40))
            write_jpeg(root / "b.jpg", (50, 60, 70))
            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])
            conn = service.require_conn()
            rows = conn.execute("SELECT embedding_id, qdrant_collection FROM embeddings ORDER BY embedding_id").fetchall()
            missing_id = rows[0]["embedding_id"]
            restored_id = rows[1]["embedding_id"]
            vector_store.delete_embedding(rows[0]["qdrant_collection"], missing_id)
            conn.execute("UPDATE embeddings SET status='missing_vector' WHERE embedding_id=?", (restored_id,))
            conn.execute(
                """
                CREATE TRIGGER fail_embedding_restore
                BEFORE UPDATE OF status ON embeddings
                WHEN OLD.status='missing_vector' AND NEW.status='active'
                BEGIN
                    SELECT RAISE(ABORT, 'restore failed');
                END
                """
            )
            conn.commit()

            with self.assertRaisesRegex(sqlite3.IntegrityError, "restore failed"):
                service._maintenance_service().verify_embedding_status(root_id=library_root["root_id"])

            self.assertFalse(conn.in_transaction)
            persisted = connect_database(service.settings.db_path)
            try:
                statuses = {
                    row["embedding_id"]: row["status"]
                    for row in persisted.execute(
                        "SELECT embedding_id, status FROM embeddings WHERE embedding_id IN (?, ?)",
                        (missing_id, restored_id),
                    ).fetchall()
                }
            finally:
                persisted.close()
            self.assertEqual("active", statuses[missing_id])
            self.assertEqual("missing_vector", statuses[restored_id])

    def test_storage_maintenance_cleans_expired_image_cluster_results(self) -> None:
        with temporary_directory() as base:
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            cluster_dir = service.settings.temp_dir / "image_clusters"
            old_result = cluster_dir / "old-job.json"
            fresh_result = cluster_dir / "fresh-job.json"
            nested_old_result = cluster_dir / "nested" / "nested-old-job.json"
            old_result.parent.mkdir(parents=True, exist_ok=True)
            nested_old_result.parent.mkdir(parents=True, exist_ok=True)
            old_result.write_text('{"job_id":"old"}', encoding="utf-8")
            fresh_result.write_text('{"job_id":"fresh"}', encoding="utf-8")
            nested_old_result.write_text('{"job_id":"nested-old"}', encoding="utf-8")
            old_mtime = time.time() - (25 * 60 * 60)
            os.utime(old_result, (old_mtime, old_mtime))
            os.utime(nested_old_result, (old_mtime, old_mtime))

            result = service.run_storage_maintenance(checkpoint=False)

            self.assertEqual(2, result["image_cluster_results"]["deleted_files"])
            self.assertGreater(result["image_cluster_results"]["deleted_bytes"], 0)
            self.assertFalse(old_result.exists())
            self.assertFalse(nested_old_result.exists())
            self.assertTrue(fresh_result.exists())

    def test_legacy_sidecar_migration_is_copy_only_and_idempotent(self) -> None:
        with temporary_directory() as base:
            root = base / "library"
            root.mkdir()
            media = root / "old.jpg"
            write_jpeg(media, (20, 40, 60))
            old_sidecar = root / ".archivesystem"
            old_thumb = old_sidecar / "thumbnails" / "old-thumb.jpg"
            write_jpeg(old_thumb, (80, 90, 100))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            asset_id = new_id()
            conn = service.require_conn()
            conn.execute("UPDATE library_roots SET sidecar_path=? WHERE root_id=?", (str(old_sidecar), library_root["root_id"]))
            conn.execute(
                """
                INSERT INTO assets(
                  asset_id, root_id, relative_path, absolute_path_hash, size_bytes,
                  mtime_ns, file_format, media_type, content_signature
                )
                VALUES (?, ?, ?, ?, ?, ?, 'jpg', 'image', ?)
                """,
                (
                    asset_id,
                    library_root["root_id"],
                    "old.jpg",
                    path_hash(media),
                    media.stat().st_size,
                    media.stat().st_mtime_ns,
                    f"{media.stat().st_size}:{media.stat().st_mtime_ns}",
                ),
            )
            conn.execute(
                """
                INSERT INTO derived_artifacts(artifact_id, asset_id, artifact_type, relative_path, artifact_path, size_bytes)
                VALUES (?, ?, 'thumbnail_jpeg', 'thumbnails/old-thumb.jpg', 'thumbnails/old-thumb.jpg', ?)
                """,
                (new_id(), asset_id, old_thumb.stat().st_size),
            )
            conn.commit()

            first = service._migrate_legacy_sidecars()
            second = service._migrate_legacy_sidecars()
            artifact = conn.execute("SELECT * FROM derived_artifacts WHERE asset_id=?", (asset_id,)).fetchone()

            self.assertEqual(1, first["copied"])
            self.assertEqual(0, second["copied"])
            self.assertEqual("thumbnail", artifact["artifact_type"])
            self.assertEqual(f"thumbnails/asset_{asset_id}.jpg", artifact["artifact_path"])
            self.assertTrue((service.settings.derived_dir / artifact["artifact_path"]).exists())
            self.assertTrue(old_thumb.exists())
            self.assertEqual(str(old_thumb), artifact["legacy_path"])


if __name__ == "__main__":
    unittest.main()
