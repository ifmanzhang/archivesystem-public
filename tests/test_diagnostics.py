from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import json
import subprocess
import unittest
from unittest.mock import patch

from backend.app.core.ids import new_id
from backend.app.domains.storage.archive_package_inventory import active_job_counts
from backend.app.infrastructure.sqlite.database import connect_database
from backend.app.maintenance.diagnostics import assert_model_cache_delete_allowed, build_diagnostic_report, _tool_check
from backend.app.maintenance.diagnostics_job_guard import ensure_no_active_jobs
from backend.app.infrastructure.vector_store import InMemoryVectorStore
from tests.scanner_fixtures import make_archive_service, make_settings, temporary_directory


class DiagnosticsTest(unittest.TestCase):
    def test_active_job_counts_classify_canonical_job_kinds(self) -> None:
        with temporary_directory() as base_text:
            service = make_archive_service(make_settings(Path(base_text) / "app_data"), InMemoryVectorStore())
            service.unlock()
            conn = service.require_conn()
            conn.executemany(
                "INSERT INTO jobs(job_id, job_kind, status, phase) VALUES (?, ?, ?, ?)",
                [
                    ("active-scan", "scan", "queued", "queued"),
                    ("active-copy", "copy_verify", "running", "copying"),
                    ("active-diagnostic", "diagnostics_action", "paused", "paused"),
                    ("finished-thumbnail", "thumbnail", "completed", "completed"),
                ],
            )
            conn.commit()

            counts = active_job_counts(conn)

            self.assertEqual(
                {"scan_jobs": 1, "copy_jobs": 1, "runtime_jobs": 1, "cleanup_plans": 0},
                counts,
            )
            with self.assertRaisesRegex(ValueError, "active jobs"):
                ensure_no_active_jobs(conn)

    def test_tool_check_reports_ok_missing_and_timeout(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            tool_path = base / "ffmpeg.exe"
            tool_path.write_text("", encoding="utf-8")
            completed = subprocess.CompletedProcess([str(tool_path), "-version"], 0, stdout="ffmpeg version 1\n", stderr="")
            with patch("backend.app.maintenance.diagnostics.subprocess.run", return_value=completed) as run:
                ok = _tool_check("tools.ffmpeg", "ffmpeg", tool_path, ["-version"])
            self.assertEqual("ok", ok["status"])
            self.assertIn(str(tool_path), ok["evidence"][0])
            run.assert_called_once()

            missing = _tool_check("tools.ffprobe", "ffprobe", base / "missing.exe", ["-version"])
            self.assertEqual("warning", missing["status"])

            with patch(
                "backend.app.maintenance.diagnostics.subprocess.run",
                side_effect=subprocess.TimeoutExpired(str(tool_path), 3),
            ):
                timeout = _tool_check("tools.exiftool", "ExifTool", tool_path, ["-ver"])
            self.assertEqual("warning", timeout["status"])
            self.assertIn("timeout", timeout["evidence"])

    def test_orphan_qdrant_collection_is_deleted_only_after_confirmed_plan(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            vector_store.ensure_collection("orphan_collection", 32)
            vector_store.upsert_embedding("orphan_collection", "orphan-point", [0.1] * 32, {"asset_id": "orphan"})

            diagnostics = service.diagnostics_api_service()
            plan = diagnostics.plan_diagnostic_action("delete_orphan_qdrant_collections")
            self.assertIn("orphan_collection", vector_store.list_collections())
            self.assertEqual(1, plan["matched_items"])
            self.assertEqual("orphan_collection", plan["matched_groups"][0]["collection"])
            self.assertIn("不会删除 SQLite 记录或原始素材文件。", plan["safety_notes"])

            result = diagnostics.execute_diagnostic_action(
                "delete_orphan_qdrant_collections",
                plan_id=plan["plan_id"],
                plan_hash=plan["plan_hash"],
            )

            self.assertEqual("completed", result["status"])
            self.assertNotIn("orphan_collection", vector_store.list_collections())
            self.assertIn("image_embeddings_v1", vector_store.list_collections())
            runtime_job = service.job_service().get_runtime_job(plan["plan_id"])
            self.assertEqual("diagnostics_action", runtime_job["job_kind"])
            self.assertEqual("completed", runtime_job["status"])

    def test_model_cache_reset_deletes_only_allowed_model_cache_dirs(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            openclip_cache = base / "models" / "openclip"
            transnet_cache = base / "models" / "transnetv2"
            (openclip_cache / "weights").mkdir(parents=True)
            (openclip_cache / "weights" / "model.bin").write_bytes(b"model")
            transnet_cache.mkdir(parents=True)
            (transnet_cache / "transnetv2.pt").write_bytes(b"model")
            settings = replace(
                make_settings(base / "app_data"),
                openclip_cache_dir=openclip_cache,
                transnetv2_model_dir=transnet_cache,
            )
            vector_store = InMemoryVectorStore()
            service = make_archive_service(settings, vector_store)
            service.unlock()

            diagnostics = service.diagnostics_api_service()
            plan = diagnostics.plan_diagnostic_action("reset_model_cache")
            self.assertEqual(2, plan["matched_items"])
            self.assertEqual(
                ["openclip 模型缓存", "transnetv2 模型缓存"],
                [item["label"] for item in plan["matched_types"]],
            )
            self.assertIn(str(openclip_cache), plan["sample_paths"])
            self.assertTrue(openclip_cache.exists())

            result = diagnostics.execute_diagnostic_action("reset_model_cache", plan_id=plan["plan_id"], plan_hash=plan["plan_hash"])

            self.assertEqual("completed", result["status"])
            self.assertFalse(openclip_cache.exists())
            self.assertFalse(transnet_cache.exists())

            with self.assertRaises(ValueError):
                assert_model_cache_delete_allowed(settings, base / "library_media", "openclip")

    def test_model_cache_reset_can_delete_selected_cache_item_only(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            openclip_cache = base / "models" / "openclip"
            transnet_cache = base / "models" / "transnetv2"
            repo_cache = openclip_cache / "models--laion--CLIP-ViT-bigG-14-laion2B-39B-b160k"
            (repo_cache / "blobs").mkdir(parents=True)
            (repo_cache / "blobs" / "weights.bin").write_bytes(b"model")
            (repo_cache / "refs").mkdir()
            (repo_cache / "refs" / "main").write_text("snapshot", encoding="utf-8")
            transnet_cache.mkdir(parents=True)
            (transnet_cache / "transnetv2.pt").write_bytes(b"model")
            settings = replace(
                make_settings(base / "app_data"),
                openclip_cache_dir=openclip_cache,
                transnetv2_model_dir=transnet_cache,
            )
            service = make_archive_service(settings, InMemoryVectorStore())
            service.unlock()

            diagnostics = service.diagnostics_api_service()
            plan = diagnostics.plan_diagnostic_action("reset_model_cache")
            openclip_group = next(group for group in plan["matched_groups"] if group["kind"] == "openclip")
            self.assertEqual("laion/CLIP-ViT-bigG-14-laion2B-39B-b160k", openclip_group["model_name"])
            self.assertEqual(2_539_567_105, openclip_group["parameter_count"])
            self.assertTrue(openclip_group["selectable"])
            self.assertEqual(2, openclip_group["cache_files"])
            self.assertGreaterEqual(len(openclip_group["cache_file_samples"]), 2)

            result = diagnostics.execute_diagnostic_action(
                "reset_model_cache",
                plan_id=plan["plan_id"],
                plan_hash=plan["plan_hash"],
                selected_item_ids=[openclip_group["item_id"]],
            )

            self.assertEqual("completed", result["status"])
            self.assertFalse(repo_cache.exists())
            self.assertTrue(transnet_cache.exists())

    def test_diagnostic_action_failure_is_visible_in_runtime(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            openclip_cache = base / "models" / "openclip"
            (openclip_cache / "weights").mkdir(parents=True)
            (openclip_cache / "weights" / "model.bin").write_bytes(b"model")
            settings = replace(make_settings(base / "app_data"), openclip_cache_dir=openclip_cache)
            service = make_archive_service(settings, InMemoryVectorStore())
            service.unlock()
            diagnostics = service.diagnostics_api_service()
            plan = diagnostics.plan_diagnostic_action("reset_model_cache")

            with self.assertRaisesRegex(ValueError, "unknown model cache item"):
                diagnostics.execute_diagnostic_action(
                    "reset_model_cache",
                    plan_id=plan["plan_id"],
                    plan_hash=plan["plan_hash"],
                    selected_item_ids=["missing-item"],
                )

            runtime_job = service.job_service().get_runtime_job(plan["plan_id"])
            summary = service.job_service().runtime_failure_summary(plan["plan_id"])
            self.assertEqual("diagnostics_action", runtime_job["job_kind"])
            self.assertEqual("failed", runtime_job["status"])
            self.assertEqual(1, summary["total_failed_items"])
            conn = service.require_conn()
            self.assertFalse(conn.in_transaction)
            persisted = connect_database(service.settings.db_path)
            try:
                persisted_runtime = persisted.execute(
                    "SELECT status, error_message FROM jobs WHERE job_id=?",
                    (plan["plan_id"],),
                ).fetchone()
            finally:
                persisted.close()
            self.assertEqual("failed", persisted_runtime["status"])
            self.assertIn("unknown model cache item", persisted_runtime["error_message"])

    def test_saving_diagnostic_report_writes_json_with_full_path_and_summary(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            report = service.diagnostics_api_service().diagnostic_report(desktop_status={"backend_port": 8001, "qdrant_port": 6333})

            saved = service.diagnostics_api_service().save_diagnostic_report(
                report=report,
                desktop_status={"backend_port": 8001, "qdrant_port": 6333, "log_dir": str(base / "logs")},
            )

            path = Path(saved["report_path"])
            self.assertTrue(path.exists())
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["report_path"], payload["report_path"])
            self.assertIn("诊断完成", payload["summary"])
            self.assertEqual(8001, payload["desktop_status"]["backend_port"])

    def test_storage_maintenance_plan_does_not_include_cache_cleanup(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            root = base / "library"
            root.mkdir()
            library_root = service.add_root(str(root))
            conn = service.require_conn()
            asset_id = new_id()
            proxy_relative = f"video_proxies/asset_{asset_id}.mp4"
            proxy_path = service.settings.derived_dir / proxy_relative
            proxy_path.parent.mkdir(parents=True, exist_ok=True)
            proxy_path.write_bytes(b"current proxy")
            conn.execute(
                """
                INSERT INTO assets(
                    asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
                    file_format, media_type, content_signature
                ) VALUES (?, ?, 'video.mp4', 'hash', 10, 1, 'mp4', 'video', ?)
                """,
                (asset_id, library_root["root_id"], asset_id),
            )
            conn.execute(
                """
                INSERT INTO derived_artifacts(
                    artifact_id, asset_id, artifact_type, relative_path, artifact_path, size_bytes
                ) VALUES (?, ?, 'video_proxy', ?, ?, ?)
                """,
                (f"{asset_id}:asset:video_proxy", asset_id, proxy_relative, proxy_relative, proxy_path.stat().st_size),
            )
            orphan_path = service.settings.derived_dir / "video_proxies" / "asset_orphan.mp4"
            orphan_path.write_bytes(b"orphan proxy")
            conn.commit()

            plan = service.diagnostics_api_service().plan_diagnostic_action("run_storage_maintenance")

            self.assertNotIn("legacy_video_proxies", {item["type"] for item in plan["matched_types"]})
            self.assertNotIn("temp_video_proxies", {item["type"] for item in plan["matched_types"]})
            self.assertNotIn(str(orphan_path), plan["sample_paths"])
            self.assertNotIn(str(proxy_path), plan["sample_paths"])
            self.assertIn("不会删除缩略图", " ".join(plan["safety_notes"]))

    def test_derived_cleanup_diagnostic_deletes_only_unreferenced_files(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            root = base / "library"
            root.mkdir()
            library_root = service.add_root(str(root))
            conn = service.require_conn()
            asset_id = new_id()
            referenced_relative = f"thumbnails/asset_{asset_id}.jpg"
            referenced_path = service.settings.derived_dir / referenced_relative
            referenced_path.parent.mkdir(parents=True, exist_ok=True)
            referenced_path.write_bytes(b"referenced thumbnail")
            orphan_path = service.settings.derived_dir / "previews" / "orphan-preview.jpg"
            orphan_path.parent.mkdir(parents=True, exist_ok=True)
            orphan_path.write_bytes(b"orphan preview")
            orphan_proxy = service.settings.derived_dir / "video_proxies" / "asset_orphan.mp4"
            orphan_proxy.parent.mkdir(parents=True, exist_ok=True)
            orphan_proxy.write_bytes(b"orphan proxy")
            temp_proxy = service.settings.temp_dir / "video_proxies" / "job-1" / "asset_temp.mp4"
            temp_proxy.parent.mkdir(parents=True, exist_ok=True)
            temp_proxy.write_bytes(b"temp proxy")
            conn.execute(
                """
                INSERT INTO assets(
                    asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
                    file_format, media_type, content_signature
                ) VALUES (?, ?, 'photo.jpg', 'hash', 10, 1, 'jpg', 'image', ?)
                """,
                (asset_id, library_root["root_id"], asset_id),
            )
            conn.execute(
                """
                INSERT INTO derived_artifacts(
                    artifact_id, asset_id, artifact_type, relative_path, artifact_path, size_bytes
                ) VALUES (?, ?, 'thumbnail', ?, ?, ?)
                """,
                (f"{asset_id}:asset:thumbnail", asset_id, referenced_relative, referenced_relative, referenced_path.stat().st_size),
            )
            conn.commit()

            diagnostics = service.diagnostics_api_service()
            plan = diagnostics.plan_diagnostic_action("cleanup_derived_data")

            self.assertEqual(3, plan["matched_items"])
            self.assertIn(str(orphan_path), plan["sample_paths"])
            self.assertIn(str(orphan_proxy), plan["sample_paths"])
            self.assertIn(str(temp_proxy), plan["sample_paths"])
            self.assertNotIn(str(referenced_path), plan["sample_paths"])
            labels = [item["label"] for item in plan["matched_types"]]
            self.assertIn("未引用预览文件", labels)
            self.assertIn("未引用视频代理文件", labels)
            self.assertIn("临时视频代理残留", labels)

            result = diagnostics.execute_diagnostic_action("cleanup_derived_data", plan_id=plan["plan_id"], plan_hash=plan["plan_hash"])

            self.assertEqual("completed", result["status"])
            self.assertFalse(orphan_path.exists())
            self.assertFalse(orphan_proxy.exists())
            self.assertFalse(temp_proxy.exists())
            self.assertTrue(referenced_path.exists())

    def test_derived_cleanup_diagnostic_includes_adjusted_preview_and_video_work_residue(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            root = base / "library"
            root.mkdir()
            library_root = service.add_root(str(root))
            conn = service.require_conn()
            asset_id = new_id()
            conn.execute(
                """
                INSERT INTO assets(
                    asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
                    file_format, media_type, content_signature
                ) VALUES (?, ?, 'photo.jpg', 'hash', 10, 1, 'jpg', 'image', ?)
                """,
                (asset_id, library_root["root_id"], asset_id),
            )
            referenced_relative = f"adjusted_previews/asset_{asset_id}.jpg"
            referenced = service.settings.derived_dir / referenced_relative
            referenced.parent.mkdir(parents=True, exist_ok=True)
            referenced.write_bytes(b"referenced adjusted")
            conn.execute(
                """
                INSERT INTO derived_artifacts(
                    artifact_id, asset_id, artifact_type, relative_path, artifact_path, size_bytes
                ) VALUES (?, ?, 'adjusted_full_preview', ?, ?, ?)
                """,
                (f"{asset_id}:asset:adjusted_full_preview", asset_id, referenced_relative, referenced_relative, referenced.stat().st_size),
            )
            orphan_adjusted = service.settings.derived_dir / "adjusted_previews" / "orphan.jpg"
            orphan_adjusted.write_bytes(b"orphan adjusted")
            temp_work = service.settings.temp_dir / "video_proxy_work" / "job-1" / "native_video_worker_progress.jsonl"
            temp_work.parent.mkdir(parents=True, exist_ok=True)
            temp_work.write_text("{}", encoding="utf-8")
            conn.commit()

            diagnostics = service.diagnostics_api_service()
            plan = diagnostics.plan_diagnostic_action("cleanup_derived_data")

            self.assertIn(str(orphan_adjusted), plan["sample_paths"])
            self.assertIn(str(temp_work), plan["sample_paths"])
            self.assertNotIn(str(referenced), plan["sample_paths"])
            self.assertIn("adjusted_previews", {item["type"] for item in plan["matched_types"]})

    def test_diagnostic_report_marks_expired_plans_and_reports_export_readiness(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            conn = service.require_conn()
            conn.execute(
                """
                INSERT INTO cleanup_plans(plan_id, plan_hash, status, types_json, payload_json, expires_at)
                VALUES ('expired-cleanup', 'hash', 'pending', '[]', '{}', '2000-01-01 00:00:00')
                """
            )
            conn.execute(
                """
                INSERT INTO import_preflight_plans(
                    plan_id, plan_hash, status, root_path, media_types_json,
                    directory_signature, totals_json, expires_at
                )
                VALUES ('expired-preflight', 'hash', 'pending', 'C:/import', '[]', 'sig', '{}', '2000-01-01 00:00:00')
                """
            )
            orphan = service.settings.derived_dir / "previews" / "orphan.jpg"
            orphan.parent.mkdir(parents=True, exist_ok=True)
            orphan.write_bytes(b"orphan")
            conn.commit()

            report = service.diagnostics_api_service().diagnostic_report()
            readiness = next(check for check in report["checks"] if check["id"] == "storage.export_readiness")

            self.assertEqual("warning", readiness["status"])
            self.assertIn("orphan_derived_files", readiness["details"]["problems"])
            self.assertEqual(1, readiness["details"]["artifacts"]["orphan_files"])
            self.assertEqual("expired", conn.execute("SELECT status FROM cleanup_plans WHERE plan_id='expired-cleanup'").fetchone()["status"])
            self.assertEqual("expired", conn.execute("SELECT status FROM import_preflight_plans WHERE plan_id='expired-preflight'").fetchone()["status"])

    def test_execute_rejects_hash_mismatch_expired_plan_and_active_jobs(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            vector_store.ensure_collection("orphan_collection", 32)
            diagnostics = service.diagnostics_api_service()
            plan = diagnostics.plan_diagnostic_action("delete_orphan_qdrant_collections")

            with self.assertRaises(ValueError):
                diagnostics.execute_diagnostic_action(
                    "delete_orphan_qdrant_collections",
                    plan_id=plan["plan_id"],
                    plan_hash="bad-hash",
                )

            plan_path = service.settings.temp_dir / "diagnostic_plans" / f"{plan['plan_id']}.json"
            stored = json.loads(plan_path.read_text(encoding="utf-8"))
            stored["expires_at"] = "2000-01-01 00:00:00"
            plan_path.write_text(json.dumps(stored), encoding="utf-8")
            with self.assertRaises(ValueError):
                diagnostics.execute_diagnostic_action(
                    "delete_orphan_qdrant_collections",
                    plan_id=plan["plan_id"],
                    plan_hash=plan["plan_hash"],
                )

            plan = diagnostics.plan_diagnostic_action("delete_orphan_qdrant_collections")
            root = base / "library"
            root.mkdir()
            library_root = service.add_root(str(root))
            conn = service.require_conn()
            conn.execute(
                "INSERT INTO jobs(job_id, root_id, job_kind, status, phase) VALUES (?, ?, 'scan', 'running', 'processing')",
                (new_id(), library_root["root_id"]),
            )
            conn.commit()
            with self.assertRaises(ValueError):
                diagnostics.execute_diagnostic_action(
                    "delete_orphan_qdrant_collections",
                    plan_id=plan["plan_id"],
                    plan_hash=plan["plan_hash"],
                )

    def test_diagnostics_report_contains_expected_categories(self) -> None:
        with temporary_directory() as base_text:
            base = Path(base_text)
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            report = build_diagnostic_report(
                settings=service.settings,
                conn=service.require_conn(),
                vector_store=service.vector_store,
                model_id=service.embedder.model_id,
            )
            categories = {check["category"] for check in report["checks"]}
            self.assertTrue({"Backend/API", "Storage/SQLite", "Qdrant", "Tools", "Models", "Video"}.issubset(categories))


if __name__ == "__main__":
    unittest.main()
