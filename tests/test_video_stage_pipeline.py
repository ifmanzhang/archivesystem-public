from __future__ import annotations

from tests.video_fixtures import *
from tests.scanner_fixtures import make_archive_service
from backend.app.domains.assets.asset_listing_query import AssetFilterQuery, AssetListQuery
from backend.app.domains.video.video_commands import VideoProcessCommand, VideoStageCommand


class VideoStagePipelineTest(unittest.TestCase):
    def test_video_processing_creates_interest_keyframe_embeddings_without_paths_in_qdrant(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_video_settings(base), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            queued = service.create_video_job(root_id=library_root["root_id"], phase="video_metadata")
            job = service.process_videos(
                VideoProcessCommand(root_id=library_root["root_id"], job_id=queued["job_id"]),
                runner=FakeVideoRunner(),
            )

            self.assertEqual(queued["job_id"], job["job_id"])
            self.assertEqual("completed", job["status"])
            conn = service.require_conn()
            asset = conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone()
            self.assertIsNotNone(asset)
            segments = conn.execute("SELECT segment_type, locator_json FROM segments WHERE asset_id=?", (asset["asset_id"],)).fetchall()
            self.assertEqual(1, sum(1 for row in segments if row["segment_type"] == "video_interest_segment"))
            self.assertEqual(1, sum(1 for row in segments if row["segment_type"] == "video_keyframe"))
            embeddings = conn.execute("SELECT * FROM embeddings WHERE asset_id=? ORDER BY embedding_id", (asset["asset_id"],)).fetchall()
            self.assertEqual(1, len(embeddings))
            self.assertEqual({row["embedding_id"] for row in embeddings}, vector_store.point_ids("image_embeddings_v1"))
            temp_proxy_root = service.settings.temp_dir / "video_proxies"
            self.assertFalse(any(temp_proxy_root.iterdir()) if temp_proxy_root.exists() else False)
            artifacts = conn.execute("SELECT artifact_type, segment_id FROM derived_artifacts WHERE asset_id=?", (asset["asset_id"],)).fetchall()
            self.assertIn("video_proxy", {row["artifact_type"] for row in artifacts})
            self.assertEqual(1, sum(1 for row in artifacts if row["artifact_type"] == "video_proxy"))
            self.assertEqual(1, sum(1 for row in artifacts if row["artifact_type"] == "video_keyframe"))
            self.assertTrue(all(row["segment_id"] for row in artifacts if row["artifact_type"] == "video_keyframe"))
            for embedding in embeddings:
                payload = vector_store.payload_for("image_embeddings_v1", embedding["embedding_id"])
                self.assertEqual("video", payload["media_type"])
                self.assertEqual("video_keyframe", payload["segment_type"])
                self.assertIn("segment_index", payload)
                self.assertIn("start_ms", payload)
                self.assertIn("end_ms", payload)
                self.assertIn("keyframe_ms", payload)
                self.assertNotIn("relative_path", payload)
                self.assertNotIn("root_path", payload)
                self.assertNotEqual(asset["asset_id"], embedding["embedding_id"])

            self.assertEqual(1, service.list_assets(AssetListQuery(filters=AssetFilterQuery(media_types=["video"])))["total"])
            self.assertEqual(0, service.list_assets(AssetListQuery(filters=AssetFilterQuery(media_types=["image"])))["total"])

            plan = service.create_cleanup_plan(
                root_id=library_root["root_id"],
                folder_path=None,
                types=["video_proxies", "video_keyframes"],
            )
            self.assertEqual(2, plan["artifact_files"])
            self.assertFalse(plan["will_delete_original_media"])
            executed = service.execute_cleanup_plan(plan["plan_id"], plan["plan_hash"])
            self.assertEqual("completed", executed["status"])
            remaining = conn.execute(
                "SELECT COUNT(*) AS count FROM derived_artifacts WHERE asset_id=? AND artifact_type LIKE 'video_%'",
                (asset["asset_id"],),
            ).fetchone()["count"]
            self.assertEqual(0, remaining)

    def test_video_stage_apis_only_run_their_requested_step(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_video_settings(base), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())

            queued_proxy = service.create_video_job(asset_id=asset["asset_id"], phase="video_proxy")
            proxy_job = service.process_video_stage(
                VideoStageCommand(stage="proxy", asset_id=asset["asset_id"], job_id=queued_proxy["job_id"]),
                runner=FakeVideoRunner(),
            )
            self.assertEqual(queued_proxy["job_id"], proxy_job["job_id"])
            self.assertEqual("completed", proxy_job["status"])
            temp_proxy_root = service.settings.temp_dir / "video_proxies"
            persistent_proxy = service.settings.derived_dir / "video_proxies" / f"asset_{asset['asset_id']}.mp4"
            self.assertTrue(persistent_proxy.exists())
            self.assertEqual(
                0,
                conn.execute("SELECT COUNT(*) AS count FROM segments WHERE asset_id=?", (asset["asset_id"],)).fetchone()["count"],
            )

            shot_job = service.process_video_stage(
                VideoStageCommand(stage="shot_detect", asset_id=asset["asset_id"]),
                runner=FakeVideoRunner(),
                shot_detector=FakeShotDetector(),
            )
            self.assertEqual("completed", shot_job["status"])
            self.assertEqual(
                0,
                conn.execute(
                    "SELECT COUNT(*) AS count FROM segments WHERE asset_id=? AND segment_type='video_interest_segment'",
                    (asset["asset_id"],),
                ).fetchone()["count"],
            )
            self.assertEqual(
                2,
                conn.execute(
                    "SELECT COUNT(*) AS count FROM segments WHERE asset_id=? AND segment_type='video_shot'",
                    (asset["asset_id"],),
                ).fetchone()["count"],
            )
            self.assertEqual(
                1,
                conn.execute("SELECT COUNT(*) AS count FROM derived_artifacts WHERE asset_id=?", (asset["asset_id"],)).fetchone()["count"],
            )

            conn.execute(
                "UPDATE assets SET scan_status='failed', scan_error='old video stage failure' WHERE asset_id=?",
                (asset["asset_id"],),
            )
            conn.commit()
            keyframe_job = service.process_video_stage(
                VideoStageCommand(stage="keyframes", asset_id=asset["asset_id"]),
                runner=FakeVideoRunner(),
            )
            self.assertEqual("completed", keyframe_job["status"])
            asset_status = conn.execute(
                "SELECT scan_status, scan_error FROM assets WHERE asset_id=?",
                (asset["asset_id"],),
            ).fetchone()
            self.assertEqual("indexed", asset_status["scan_status"])
            self.assertIsNone(asset_status["scan_error"])
            self.assertEqual(
                2,
                conn.execute(
                    "SELECT COUNT(*) AS count FROM derived_artifacts WHERE asset_id=? AND artifact_type='video_keyframe'",
                    (asset["asset_id"],),
                ).fetchone()["count"],
            )
            self.assertEqual(
                0,
                conn.execute("SELECT COUNT(*) AS count FROM embeddings WHERE asset_id=?", (asset["asset_id"],)).fetchone()["count"],
            )

            embedding_job = service.process_video_stage(
                VideoStageCommand(stage="embeddings", asset_id=asset["asset_id"]),
                runner=FakeVideoRunner(),
            )
            self.assertEqual("completed", embedding_job["status"])
            self.assertEqual(
                2,
                conn.execute("SELECT COUNT(*) AS count FROM embeddings WHERE asset_id=?", (asset["asset_id"],)).fetchone()["count"],
            )
            for embedding in conn.execute("SELECT embedding_id FROM embeddings WHERE asset_id=?", (asset["asset_id"],)).fetchall():
                payload = vector_store.payload_for("image_embeddings_v1", embedding["embedding_id"])
                self.assertEqual("video", payload["media_type"])
                self.assertEqual("video_keyframe", payload["segment_type"])

            cleanup_job = service.process_video_stage(
                VideoStageCommand(stage="cleanup_proxies", asset_id=asset["asset_id"]),
                runner=FakeVideoRunner(),
            )
            self.assertEqual("completed", cleanup_job["status"])
            self.assertFalse(any(temp_proxy_root.glob(f"*/asset_{asset['asset_id']}.mp4")))
            self.assertFalse(persistent_proxy.exists())
            self.assertEqual(
                2,
                conn.execute(
                    "SELECT COUNT(*) AS count FROM derived_artifacts WHERE asset_id=? AND artifact_type='video_keyframe'",
                    (asset["asset_id"],),
                ).fetchone()["count"],
            )

    def test_proxy_stage_reuses_existing_complete_temp_proxy(self) -> None:
        class FailingRenderRunner(FakeVideoRunner):
            def render_proxy(self, source: Path, target: Path, lut, *, height: int, cpu_fallback: bool):
                raise RuntimeError("proxy should have been reused")

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")

            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())
            existing_proxy = service.settings.derived_dir / "video_proxies" / f"asset_{asset['asset_id']}.mp4"
            existing_proxy.parent.mkdir(parents=True, exist_ok=True)
            existing_proxy.write_bytes(b"complete existing proxy")
            conn.execute(
                """
                INSERT INTO derived_artifacts(artifact_id, asset_id, artifact_type, relative_path, artifact_path, size_bytes)
                VALUES (?, ?, 'video_proxy', ?, ?, ?)
                """,
                (
                    f"{asset['asset_id']}:asset:video_proxy",
                    asset["asset_id"],
                    existing_proxy.relative_to(service.settings.derived_dir).as_posix(),
                    existing_proxy.relative_to(service.settings.derived_dir).as_posix(),
                    existing_proxy.stat().st_size,
                ),
            )
            conn.commit()

            job = service.process_video_stage(
                VideoStageCommand(stage="proxy", asset_id=asset["asset_id"]),
                runner=FailingRenderRunner(),
            )

            self.assertEqual("completed", job["status"])
            self.assertEqual(1, job["processed_files"])
            self.assertEqual(0, job["failed_files"])
            self.assertEqual(0, job["updated_assets"])
            self.assertTrue(existing_proxy.exists())

    def test_proxy_stage_reuses_existing_persistent_proxy_after_reunlock(self) -> None:
        class FailingRenderRunner(FakeVideoRunner):
            def render_proxy(self, source: Path, target: Path, lut, *, height: int, cpu_fallback: bool):
                raise RuntimeError("proxy should have been reused after restart")

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")

            settings = make_video_settings(base)
            service = make_archive_service(settings, InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())
            first_job = service.process_video_stage(
                VideoStageCommand(stage="proxy", asset_id=asset["asset_id"]),
                runner=FakeVideoRunner(),
            )
            self.assertEqual("completed", first_job["status"])

            reopened = make_archive_service(settings, InMemoryVectorStore())
            reopened.unlock()
            job = reopened.process_video_stage(
                VideoStageCommand(stage="proxy", asset_id=asset["asset_id"]),
                runner=FailingRenderRunner(),
            )

            self.assertEqual("completed", job["status"])
            self.assertEqual(1, job["processed_files"])
            self.assertEqual(0, job["updated_assets"])

    def test_shot_detect_reuses_persistent_proxy_without_temp_render(self) -> None:
        class FailingRenderRunner(FakeVideoRunner):
            def render_proxy(self, source: Path, target: Path, lut, *, height: int, cpu_fallback: bool):
                raise RuntimeError("shot detect should have reused persistent proxy")

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")

            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())
            proxy_job = service.process_video_stage(
                VideoStageCommand(stage="proxy", asset_id=asset["asset_id"]),
                runner=FakeVideoRunner(),
            )
            self.assertEqual("completed", proxy_job["status"])

            shot_job = service.process_video_stage(
                VideoStageCommand(stage="shot_detect", asset_id=asset["asset_id"]),
                runner=FailingRenderRunner(),
            )

            self.assertEqual("completed", shot_job["status"])
            self.assertFalse(any((service.settings.temp_dir / "video_proxies").glob(f"*/asset_{asset['asset_id']}.mp4")))
            self.assertEqual(
                1,
                conn.execute(
                    "SELECT COUNT(*) AS count FROM segments WHERE asset_id=? AND segment_type='video_interest_segment'",
                    (asset["asset_id"],),
                ).fetchone()["count"],
            )

    def test_shot_detect_content_mode_writes_shot_segments(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")

            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())

            shot_job = service.process_video_stage(
                VideoStageCommand(stage="shot_detect", asset_id=asset["asset_id"], shot_detector="content"),
                runner=FakeVideoRunner(),
            )

            self.assertEqual("completed", shot_job["status"])
            self.assertEqual(
                2,
                conn.execute(
                    "SELECT COUNT(*) AS count FROM segments WHERE asset_id=? AND segment_type='video_shot'",
                    (asset["asset_id"],),
                ).fetchone()["count"],
            )
            self.assertEqual(
                0,
                conn.execute(
                    "SELECT COUNT(*) AS count FROM segments WHERE asset_id=? AND segment_type='video_interest_segment'",
                    (asset["asset_id"],),
                ).fetchone()["count"],
            )

    def test_full_process_reuses_persistent_proxy_without_rerendering(self) -> None:
        class FailingRenderRunner(FakeVideoRunner):
            def render_proxy(self, source: Path, target: Path, lut, *, height: int, cpu_fallback: bool):
                raise RuntimeError("full process should have reused persistent proxy")

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_video_settings(base), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())
            proxy_job = service.process_video_stage(
                VideoStageCommand(stage="proxy", asset_id=asset["asset_id"]),
                runner=FakeVideoRunner(),
            )
            self.assertEqual("completed", proxy_job["status"])

            job = service.process_videos(
                VideoProcessCommand(asset_id=asset["asset_id"]),
                runner=FailingRenderRunner(),
            )

            self.assertEqual("completed", job["status"])
            self.assertEqual(
                1,
                conn.execute(
                    "SELECT COUNT(*) AS count FROM segments WHERE asset_id=? AND segment_type='video_interest_segment'",
                    (asset["asset_id"],),
                ).fetchone()["count"],
            )

    def test_full_process_content_mode_writes_shot_segments(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_video_settings(base), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())

            job = service.process_videos(
                VideoProcessCommand(asset_id=asset["asset_id"], shot_detector="content"),
                runner=FakeVideoRunner(),
            )

            self.assertEqual("completed", job["status"])
            self.assertEqual(
                2,
                conn.execute(
                    "SELECT COUNT(*) AS count FROM segments WHERE asset_id=? AND segment_type='video_shot'",
                    (asset["asset_id"],),
                ).fetchone()["count"],
            )
            self.assertEqual(
                0,
                conn.execute(
                    "SELECT COUNT(*) AS count FROM segments WHERE asset_id=? AND segment_type='video_interest_segment'",
                    (asset["asset_id"],),
                ).fetchone()["count"],
            )
            self.assertEqual(
                2,
                conn.execute(
                    "SELECT COUNT(*) AS count FROM derived_artifacts WHERE asset_id=? AND artifact_type='video_keyframe'",
                    (asset["asset_id"],),
                ).fetchone()["count"],
            )

    def test_full_process_persists_proxy_and_reuses_after_reunlock(self) -> None:
        class FailingRenderRunner(FakeVideoRunner):
            def render_proxy(self, source: Path, target: Path, lut, *, height: int, cpu_fallback: bool):
                raise RuntimeError("full process should have reused persisted proxy after restart")

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")

            settings = make_video_settings(base)
            vector_store = InMemoryVectorStore()
            service = make_archive_service(settings, vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            first_job = service.process_videos(
                VideoProcessCommand(root_id=library_root["root_id"]),
                runner=FakeVideoRunner(),
            )
            self.assertEqual("completed", first_job["status"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())
            persistent_proxy = settings.derived_dir / "video_proxies" / f"asset_{asset['asset_id']}.mp4"
            self.assertTrue(persistent_proxy.exists())
            self.assertEqual(
                1,
                conn.execute(
                    "SELECT COUNT(*) AS count FROM derived_artifacts WHERE asset_id=? AND artifact_type='video_proxy'",
                    (asset["asset_id"],),
                ).fetchone()["count"],
            )

            reopened = make_archive_service(settings, InMemoryVectorStore())
            reopened.unlock()
            second_job = reopened.process_videos(
                VideoProcessCommand(asset_id=asset["asset_id"]),
                runner=FailingRenderRunner(),
            )

            self.assertEqual("completed", second_job["status"])
            self.assertEqual(1, second_job["processed_files"])
            self.assertEqual(0, second_job["failed_files"])

    def test_full_process_force_rerenders_persistent_proxy(self) -> None:
        class CountingRunner(FakeVideoRunner):
            def __init__(self) -> None:
                self.render_calls = 0

            def render_proxy(self, source: Path, target: Path, lut, *, height: int, cpu_fallback: bool):
                self.render_calls += 1
                return super().render_proxy(source, target, lut, height=height, cpu_fallback=cpu_fallback)

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")

            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            self.assertEqual(
                "completed",
                service.process_videos(
                    VideoProcessCommand(root_id=library_root["root_id"]),
                    runner=FakeVideoRunner(),
                )["status"],
            )
            runner = CountingRunner()

            job = service.process_videos(
                VideoProcessCommand(root_id=library_root["root_id"], force=True),
                runner=runner,
            )

            self.assertEqual("completed", job["status"])
            self.assertEqual(1, runner.render_calls)

    def test_full_process_skips_missing_files_without_failed_count(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            source = root / "clip.mp4"
            source.write_bytes(b"synthetic video fixture")

            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())
            source.unlink()

            job = service.process_videos(
                VideoProcessCommand(asset_id=asset["asset_id"]),
                runner=FakeVideoRunner(),
            )

            self.assertEqual("completed", job["status"])
            self.assertEqual(1, job["processed_files"])
            self.assertEqual(0, job["failed_files"])
            self.assertEqual(1, job["skipped_files"])
            asset_status = conn.execute(
                "SELECT file_status, scan_status, scan_error FROM assets WHERE asset_id=?",
                (asset["asset_id"],),
            ).fetchone()
            self.assertEqual("missing", asset_status["file_status"])
            self.assertNotEqual("failed", asset_status["scan_status"])
            self.assertIn("missing", asset_status["scan_error"])

    def test_full_process_continues_after_one_asset_fails(self) -> None:
        class SelectivelyFailingRunner(FakeVideoRunner):
            def render_proxy(self, source: Path, target: Path, lut, *, height: int, cpu_fallback: bool):
                if source.name == "a-fails.mp4":
                    raise RuntimeError("synthetic first asset failure")
                return super().render_proxy(source, target, lut, height=height, cpu_fallback=cpu_fallback)

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "a-fails.mp4").write_bytes(b"synthetic video fixture")
            (root / "b-succeeds.mp4").write_bytes(b"synthetic video fixture")

            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()

            job = service.process_videos(
                VideoProcessCommand(root_id=library_root["root_id"]),
                runner=SelectivelyFailingRunner(),
            )

            self.assertEqual("completed_with_errors", job["status"])
            self.assertEqual(2, job["processed_files"])
            self.assertEqual(1, job["failed_files"])
            items = conn.execute(
                "SELECT relative_path, status FROM job_items WHERE job_id=? ORDER BY relative_path",
                (job["job_id"],),
            ).fetchall()
            self.assertEqual(
                [("a-fails.mp4", "failed"), ("b-succeeds.mp4", "succeeded")],
                [(item["relative_path"], item["status"]) for item in items],
            )

    def test_full_process_continues_after_source_lookup_permission_error(self) -> None:
        from backend.app.domains.video.video_file_service import VideoFileService

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "a-denied.mp4").write_bytes(b"synthetic video fixture")
            (root / "b-succeeds.mp4").write_bytes(b"synthetic video fixture")

            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            real_source_path = VideoFileService.asset_source_path

            def resolve_source(video_files, root_path, asset):
                if asset["relative_path"] == "a-denied.mp4":
                    raise PermissionError("synthetic source permission failure")
                return real_source_path(video_files, root_path, asset)

            with mock.patch.object(VideoFileService, "asset_source_path", new=resolve_source):
                job = service.process_videos(
                    VideoProcessCommand(root_id=library_root["root_id"]),
                    runner=FakeVideoRunner(),
                )

            self.assertEqual("completed_with_errors", job["status"])
            self.assertEqual(2, job["processed_files"])
            self.assertEqual(1, job["failed_files"])
            items = conn.execute(
                "SELECT relative_path, status, error_message FROM job_items WHERE job_id=? ORDER BY relative_path",
                (job["job_id"],),
            ).fetchall()
            self.assertEqual(["failed", "succeeded"], [item["status"] for item in items])
            self.assertIn("synthetic source permission failure", items[0]["error_message"])

    def test_full_process_cancel_marks_item_and_job_cancelled(self) -> None:
        class CancellingRunner(FakeVideoRunner):
            def __init__(self) -> None:
                self.received_cancel_check = False

            def render_proxy(
                self,
                source: Path,
                target: Path,
                lut,
                *,
                height: int,
                cpu_fallback: bool,
                progress_callback=None,
                cancel_check=None,
            ):
                self.received_cancel_check = cancel_check is not None
                from backend.app.domains.video.video_proxy_cancel import VideoProxyCancelled

                raise VideoProxyCancelled("full process cancelled by test")

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")

            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())
            runner = CancellingRunner()

            job = service.process_videos(
                VideoProcessCommand(asset_id=asset["asset_id"]),
                runner=runner,
            )
            item = conn.execute(
                "SELECT status, error_message FROM job_items WHERE job_id=?",
                (job["job_id"],),
            ).fetchone()

            self.assertTrue(runner.received_cancel_check)
            self.assertEqual("cancelled", job["status"])
            self.assertEqual("cancelled", item["status"])
            self.assertIn("cancelled", item["error_message"])
            canonical_job = conn.execute(
                "SELECT status, phase FROM jobs WHERE job_id=?",
                (job["job_id"],),
            ).fetchone()
            self.assertEqual(("cancelled", "cancelled"), (canonical_job["status"], canonical_job["phase"]))
            self.assertEqual(
                0,
                conn.execute(
                    "SELECT COUNT(*) AS count FROM derived_artifacts WHERE asset_id=? AND artifact_type='video_proxy'",
                    (asset["asset_id"],),
                ).fetchone()["count"],
            )
            self.assertFalse((service.settings.derived_dir / "video_proxies" / f"asset_{asset['asset_id']}.mp4").exists())
            self.assertFalse((service.settings.temp_dir / "video_proxies" / job["job_id"]).exists())
            self.assertFalse((service.settings.temp_dir / "video_interest" / job["job_id"]).exists())

    def test_full_process_marks_started_job_failed_when_setup_raises(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")

            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())
            queued = service.create_video_job(asset_id=asset["asset_id"], phase="video_metadata")

            with mock.patch(
                "backend.app.domains.video.video_workflow_service.make_workflow_shot_detector",
                side_effect=RuntimeError("synthetic detector setup failure"),
            ):
                with self.assertRaisesRegex(RuntimeError, "synthetic detector setup failure"):
                    service.process_videos(
                        VideoProcessCommand(
                            asset_id=asset["asset_id"],
                            job_id=queued["job_id"],
                            shot_detector="synthetic_detector",
                        ),
                        runner=FakeVideoRunner(),
                    )

            failed_job = conn.execute(
                "SELECT status, error_message FROM jobs WHERE job_id=?",
                (queued["job_id"],),
            ).fetchone()
            self.assertEqual("failed", failed_job["status"])
            self.assertIn("synthetic detector setup failure", failed_job["error_message"])

    def test_full_and_stage_batches_preserve_safe_boundary_names(self) -> None:
        from backend.app.domains.jobs.worker_control import job_safe_boundary_decision as real_decision

        class BoundaryCheckingRunner(FakeVideoRunner):
            def render_proxy(
                self,
                source: Path,
                target: Path,
                lut,
                *,
                height: int,
                cpu_fallback: bool,
                progress_callback=None,
                cancel_check=None,
            ):
                if cancel_check is None:
                    raise AssertionError("video proxy runner did not receive a cancel check")
                cancel_check()
                return super().render_proxy(source, target, lut, height=height, cpu_fallback=cpu_fallback)

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")
            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            asset = dict(service.require_conn().execute("SELECT * FROM assets WHERE media_type='video'").fetchone())
            seen_boundaries: list[str | None] = []

            def record_boundary(conn, job_id, **kwargs):
                seen_boundaries.append(kwargs.get("safe_boundary"))
                return real_decision(conn, job_id, **kwargs)

            with mock.patch(
                "backend.app.domains.video.video_asset_batch.job_safe_boundary_decision",
                side_effect=record_boundary,
            ):
                service.process_videos(
                    VideoProcessCommand(asset_id=asset["asset_id"]),
                    runner=BoundaryCheckingRunner(),
                )
                self.assertEqual(
                    {"video_full:asset_loop", "video_full:proxy_runner", "video_full:final"},
                    set(seen_boundaries),
                )
                seen_boundaries.clear()
                service.process_video_stage(
                    VideoStageCommand(stage="proxy", asset_id=asset["asset_id"], force=True),
                    runner=BoundaryCheckingRunner(),
                )
                self.assertEqual(
                    {"video_stage:proxy", "video_stage:proxy:proxy_runner", "video_stage:proxy:final"},
                    set(seen_boundaries),
                )

    def test_proxy_stage_force_rerenders_existing_persistent_proxy(self) -> None:
        class CountingRunner(FakeVideoRunner):
            def __init__(self) -> None:
                self.render_calls = 0

            def render_proxy(self, source: Path, target: Path, lut, *, height: int, cpu_fallback: bool):
                self.render_calls += 1
                return super().render_proxy(source, target, lut, height=height, cpu_fallback=cpu_fallback)

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")

            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())
            self.assertEqual(
                "completed",
                service.process_video_stage(
                    VideoStageCommand(stage="proxy", asset_id=asset["asset_id"]),
                    runner=FakeVideoRunner(),
                )["status"],
            )
            runner = CountingRunner()

            job = service.process_video_stage(
                VideoStageCommand(stage="proxy", asset_id=asset["asset_id"], force=True),
                runner=runner,
            )

            self.assertEqual("completed", job["status"])
            self.assertEqual(1, runner.render_calls)
            self.assertEqual(1, job["updated_assets"])

    def test_proxy_stage_cancel_marks_item_cancelled(self) -> None:
        class CancellingRunner(FakeVideoRunner):
            def __init__(self) -> None:
                self.received_cancel_check = False

            def render_proxy(self, source: Path, target: Path, lut, *, height: int, cpu_fallback: bool, progress_callback=None, cancel_check=None):
                self.received_cancel_check = cancel_check is not None
                from backend.app.domains.video.video_proxy_cancel import VideoProxyCancelled

                raise VideoProxyCancelled("cancelled by test")

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")

            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())
            queued = service.create_video_job(asset_id=asset["asset_id"], phase="video_proxy")
            runner = CancellingRunner()

            job = service.process_video_stage(
                VideoStageCommand(stage="proxy", asset_id=asset["asset_id"], job_id=queued["job_id"]),
                runner=runner,
            )
            item = conn.execute("SELECT status, error_message FROM job_items WHERE job_id=?", (job["job_id"],)).fetchone()

            self.assertTrue(runner.received_cancel_check)
            self.assertEqual("cancelled", job["status"])
            self.assertEqual("cancelled", item["status"])
            self.assertIn("cancelled", item["error_message"])

    def test_video_cancelled_before_worker_start_is_not_reclassified_as_failed(self) -> None:
        class CountingRunner(FakeVideoRunner):
            def __init__(self) -> None:
                self.render_calls = 0

            def render_proxy(self, source: Path, target: Path, lut, *, height: int, cpu_fallback: bool):
                self.render_calls += 1
                return super().render_proxy(source, target, lut, height=height, cpu_fallback=cpu_fallback)

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "queued.mp4").write_bytes(b"synthetic video fixture")
            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())
            queued = service.create_video_job(asset_id=asset["asset_id"], phase="video_proxy")
            service.cancel_job(queued["job_id"])
            runner = CountingRunner()

            result = service.process_video_stage(
                VideoStageCommand(stage="proxy", asset_id=asset["asset_id"], job_id=queued["job_id"]),
                runner=runner,
            )

            self.assertEqual("cancelled", result["status"])
            self.assertEqual(0, runner.render_calls)
            self.assertEqual(
                0,
                conn.execute("SELECT COUNT(*) AS count FROM job_items WHERE job_id=?", (queued["job_id"],)).fetchone()["count"],
            )

    def test_proxy_stage_releases_idle_embedder_gpu_before_rendering(self) -> None:
        class FakeEmbedder:
            def __init__(self) -> None:
                self.release_calls = 0

            def release_gpu(self) -> None:
                self.release_calls += 1

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")

            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            fake_embedder = FakeEmbedder()
            service.embedder = fake_embedder
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())

            job = service.process_video_stage(
                VideoStageCommand(stage="proxy", asset_id=asset["asset_id"]),
                runner=FakeVideoRunner(),
            )

            self.assertEqual("completed", job["status"])
            self.assertEqual(1, fake_embedder.release_calls)

    def test_video_stage_skips_missing_files_without_failed_proxy_count(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            source = root / "clip.mp4"
            source.write_bytes(b"synthetic video fixture")

            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())
            source.unlink()

            job = service.process_video_stage(
                VideoStageCommand(stage="proxy", asset_id=asset["asset_id"]),
                runner=FakeVideoRunner(),
            )

            self.assertEqual("completed", job["status"])
            self.assertEqual(0, job["failed_files"])
            self.assertEqual(1, job["skipped_files"])
            asset_status = conn.execute(
                "SELECT file_status, scan_status, scan_error FROM assets WHERE asset_id=?",
                (asset["asset_id"],),
            ).fetchone()
            self.assertEqual("missing", asset_status["file_status"])
            self.assertEqual("video file is missing", asset_status["scan_error"])
            self.assertNotEqual("failed", asset_status["scan_status"])

    def test_cleanup_stage_does_not_require_the_source_file(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            source = root / "clip.mp4"
            source.write_bytes(b"synthetic video fixture")

            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())
            proxy_job = service.process_video_stage(
                VideoStageCommand(stage="proxy", asset_id=asset["asset_id"]),
                runner=FakeVideoRunner(),
            )
            self.assertEqual("completed", proxy_job["status"])
            persistent_proxy = service.settings.derived_dir / "video_proxies" / f"asset_{asset['asset_id']}.mp4"
            self.assertTrue(persistent_proxy.exists())
            source.unlink()

            cleanup_job = service.process_video_stage(
                VideoStageCommand(stage="cleanup_proxies", asset_id=asset["asset_id"]),
                runner=FakeVideoRunner(),
            )

            self.assertEqual("completed", cleanup_job["status"])
            self.assertEqual(0, cleanup_job["skipped_files"])
            self.assertEqual(0, cleanup_job["failed_files"])
            self.assertFalse(persistent_proxy.exists())

    def test_video_stage_failure_marks_job_item_and_asset_diagnostic(self) -> None:
        class FailingProxyRunner(FakeVideoRunner):
            def render_proxy(self, source: Path, target: Path, lut, *, height: int, cpu_fallback: bool):
                raise RuntimeError("synthetic proxy failure")

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")

            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())

            job = service.process_video_stage(
                VideoStageCommand(stage="proxy", asset_id=asset["asset_id"]),
                runner=FailingProxyRunner(),
            )
            item = conn.execute("SELECT status, error_message FROM job_items WHERE job_id=?", (job["job_id"],)).fetchone()
            asset_status = conn.execute("SELECT scan_status, scan_error FROM assets WHERE asset_id=?", (asset["asset_id"],)).fetchone()

            self.assertEqual("completed_with_errors", job["status"])
            self.assertEqual(1, job["failed_files"])
            self.assertEqual("failed", item["status"])
            self.assertIn("synthetic proxy failure", item["error_message"])
            self.assertEqual("failed", asset_status["scan_status"])
            self.assertIn("synthetic proxy failure", asset_status["scan_error"])

    def test_interest_split_auto_creates_missing_temporary_proxy(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "clip.mp4").write_bytes(b"synthetic video fixture")

            service = make_archive_service(make_video_settings(base), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())

            job = service.process_video_stage(
                VideoStageCommand(stage="shot_detect", asset_id=asset["asset_id"]),
                runner=FakeVideoRunner(),
            )

            self.assertEqual("completed", job["status"])
            self.assertEqual(
                1,
                conn.execute(
                    "SELECT COUNT(*) AS count FROM segments WHERE asset_id=? AND segment_type='video_interest_segment'",
                    (asset["asset_id"],),
                ).fetchone()["count"],
            )
            self.assertTrue(any((service.settings.temp_dir / "video_proxies").glob(f"*/asset_{asset['asset_id']}.mp4")))

            for proxy_path in (service.settings.temp_dir / "video_proxies").glob(f"*/asset_{asset['asset_id']}.mp4"):
                proxy_path.unlink()
            keyframe_job = service.process_video_stage(
                VideoStageCommand(stage="keyframes", asset_id=asset["asset_id"]),
                runner=FakeVideoRunner(),
            )
            self.assertEqual("completed", keyframe_job["status"])
            self.assertEqual(
                1,
                conn.execute(
                    "SELECT COUNT(*) AS count FROM derived_artifacts WHERE asset_id=? AND artifact_type='video_keyframe'",
                    (asset["asset_id"],),
                ).fetchone()["count"],
            )


if __name__ == "__main__":
    unittest.main()


if __name__ == "__main__":
    unittest.main()
