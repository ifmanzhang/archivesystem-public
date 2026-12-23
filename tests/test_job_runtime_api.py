from __future__ import annotations

import json
from pathlib import Path
import shutil
import threading
import unittest
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.api_models import VideoProcessRequest
from backend.app.domains.jobs.job_service import JobService
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.domains.video.video_commands import (
    VideoProcessCommand,
    VideoStageCommand,
)
from backend.app.infrastructure.sqlite.database import connect_database, init_schema
from backend.app.routes.jobs import create_jobs_router


SANDBOX_TMP = Path(".test_tmp").resolve()

VIDEO_REQUEST_VALUES = {
    "root_id": "root-1",
    "folder_path": "video",
    "asset_id": "video-a",
    "limit": 7,
    "force": True,
    "shot_detector": "content",
    "cut_threshold": 0.0,
    "gradual_threshold": 1.0,
    "min_shot_frames": 1,
    "merge_gap_frames": 0,
    "sample_interval_seconds": 0.25,
    "min_segment_seconds": 1.5,
    "target_segment_seconds": 2.5,
    "max_segment_seconds": 3.5,
    "keyframes_per_segment": 4,
}

VIDEO_ROUTE_CASES = (
    ("/api/videos/process", None, "video_metadata", "video-process", VideoProcessCommand),
    ("/api/videos/proxy", "proxy", "video_proxy", "video-proxy", VideoStageCommand),
    (
        "/api/videos/shot-detect",
        "shot_detect",
        "video_shot_detect",
        "video-shot_detect",
        VideoStageCommand,
    ),
    (
        "/api/videos/keyframes",
        "keyframes",
        "video_keyframe_extract",
        "video-keyframes",
        VideoStageCommand,
    ),
    (
        "/api/videos/embeddings",
        "embeddings",
        "video_embedding",
        "video-embeddings",
        VideoStageCommand,
    ),
    (
        "/api/videos/cleanup-proxies",
        "cleanup_proxies",
        "video_proxy_cleanup",
        "video-cleanup_proxies",
        VideoStageCommand,
    ),
)


class FakeImportService:
    def __init__(self, calls: list[dict]) -> None:
        self.calls = calls

    def scan_root(self, root_id: str, **kwargs):
        self.calls.append({"method": "scan_root", "root_id": root_id, **kwargs})
        return {"status": "queued"}

    def backfill_metadata(self, root_id: str, limit=None, **kwargs):
        self.calls.append({"method": "backfill_metadata", "root_id": root_id, "limit": limit, **kwargs})
        return {"status": "queued"}

    def backfill_thumbnails(self, root_id: str, limit=None, **kwargs):
        self.calls.append({"method": "backfill_thumbnails", "root_id": root_id, "limit": limit, **kwargs})
        return {"status": "queued"}

    def backfill_embeddings(self, root_id: str, limit=None, **kwargs):
        self.calls.append({"method": "backfill_embeddings", "root_id": root_id, "limit": limit, **kwargs})
        return {"status": "queued"}


class FakeVideoService:
    def __init__(self, calls: list[dict]) -> None:
        self.calls = calls

    def process_videos(self, command: VideoProcessCommand):
        self.calls.append({"method": "process_videos", "command": command})
        return {"status": "queued"}

    def process_video_stage(self, command: VideoStageCommand):
        self.calls.append(
            {
                "method": "process_video_stage",
                "command": command,
                "stage": command.stage,
                "normalized_stage": command.normalized_stage,
            }
        )
        return {"status": "queued"}


class FakeCopyJobService:
    def __init__(self, jobs: JobService, calls: list[str]) -> None:
        self.jobs = jobs
        self.calls = calls

    def pause_job(self, job_id: str):
        self.calls.append("pause")
        return self.jobs.pause_job(job_id)

    def resume_job(self, job_id: str):
        self.calls.append("resume")
        return self.jobs.resume_job(job_id)

    def cancel_job(self, job_id: str):
        self.calls.append("cancel")
        return self.jobs.cancel_job(job_id)

    def retry_job(self, job_id: str, **kwargs):
        self.calls.append("retry")
        return self.jobs.retry_runtime_job(job_id, **kwargs)


class JobRuntimeApiTest(unittest.TestCase):
    def setUp(self) -> None:
        SANDBOX_TMP.mkdir(parents=True, exist_ok=True)
        self.tmp = SANDBOX_TMP / f"job-runtime-api-{uuid4().hex}"
        self.tmp.mkdir()
        self.conn = connect_database(self.tmp / "archive.db")
        init_schema(self.conn)
        self.conn.execute(
            "INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path) VALUES ('root-1', 'Root', ?, ?)",
            (str(self.tmp / "media"), str(self.tmp / "sidecar")),
        )
        self.conn.execute(
            """
            INSERT INTO assets(
              asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
              file_format, media_type, content_signature
            )
            VALUES ('asset-a', 'root-1', 'folder/a.raw', 'asset-a-hash', 1, 1, 'raw', 'image', 'sig-a')
            """,
        )
        self.conn.execute(
            """
            INSERT INTO assets(
              asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
              file_format, media_type, content_signature
            )
            VALUES ('video-a', 'root-1', 'video/a.mov', 'video-a-hash', 1, 1, 'mov', 'video', 'sig-video-a')
            """,
        )
        self.conn.commit()
        lock = threading.RLock()
        job_service = JobService(lock=lock, require_conn=lambda: self.conn)
        self.import_calls: list[dict] = []
        self.video_calls: list[dict] = []
        self.copy_calls: list[str] = []
        self.detached: list[str] = []

        app = FastAPI()
        app.include_router(
            create_jobs_router(
                require_job_service=lambda: job_service,
                require_import_service=lambda: FakeImportService(self.import_calls),
                require_video_service=lambda: FakeVideoService(self.video_calls),
                require_maintenance_service=lambda: object(),
                run_detached=lambda name, func: (self.detached.append(name), func())[-1],
                require_copy_job_service=lambda: FakeCopyJobService(job_service, self.copy_calls),
            )
        )
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_video_http_routes_preserve_payload_queue_and_command_contracts(self) -> None:
        payload = {
            **VIDEO_REQUEST_VALUES,
            "asset_ids": ["must-not-cross-http-boundary"],
            "future_option": "ignored",
        }
        expected_scope = {
            "root_id": "root-1",
            "folder_path": "video",
            "asset_id": "video-a",
        }

        for path, stage, phase, detached_name, command_type in VIDEO_ROUTE_CASES:
            with self.subTest(path=path):
                self.video_calls.clear()
                self.detached.clear()

                response = self.client.post(path, json=payload)

                self.assertEqual(200, response.status_code, response.text)
                body = response.json()
                self.assertEqual(
                    {
                        "queued": True,
                        "root_id": "root-1",
                        "asset_id": "video-a",
                        "stage": stage,
                        "job_id": body["job_id"],
                    },
                    body,
                )
                self.assertEqual([detached_name], self.detached)
                self.assertEqual(1, len(self.video_calls))

                call = self.video_calls[0]
                self.assertEqual(
                    "process_videos" if stage is None else "process_video_stage",
                    call["method"],
                )
                command = call["command"]
                self.assertIs(type(command), command_type)
                self.assertEqual(body["job_id"], command.job_id)
                self.assertEqual((), command.asset_ids)
                self.assertIsNone(command.target_asset_ids())
                for field, expected in VIDEO_REQUEST_VALUES.items():
                    with self.subTest(path=path, field=field):
                        self.assertEqual(expected, getattr(command, field))
                self.assertFalse(hasattr(command, "future_option"))
                if stage is not None:
                    self.assertEqual(stage, command.stage)

                expected_options = dict(VIDEO_REQUEST_VALUES)
                if stage is not None:
                    expected_options = {"stage": stage, **expected_options}
                self.assertEqual(expected_options, command.job_options())

                stored = self.client.get(f"/api/jobs/{body['job_id']}")
                self.assertEqual(200, stored.status_code, stored.text)
                stored_job = stored.json()
                self.assertEqual("video", stored_job["job_kind"])
                self.assertEqual(phase, stored_job["phase"])
                self.assertEqual(expected_scope, json.loads(stored_job["scope_json"]))
                self.assertEqual(
                    expected_options,
                    json.loads(stored_job["options_json"]),
                )
                self.assertNotIn("asset_ids", json.loads(stored_job["options_json"]))

    def test_video_http_payload_keeps_numeric_validation_boundaries(self) -> None:
        invalid_values = (
            ("cut_threshold", -0.01),
            ("cut_threshold", 1.01),
            ("gradual_threshold", -0.01),
            ("gradual_threshold", 1.01),
            ("min_shot_frames", 0),
            ("merge_gap_frames", -1),
            ("sample_interval_seconds", 0),
            ("min_segment_seconds", 0),
            ("target_segment_seconds", 0),
            ("max_segment_seconds", 0),
            ("keyframes_per_segment", 0),
        )

        for field, value in invalid_values:
            with self.subTest(field=field, value=value):
                with self.assertRaises(ValidationError):
                    VideoProcessRequest(**{**VIDEO_REQUEST_VALUES, field: value})

    def test_create_list_detail_and_items(self) -> None:
        response = self.client.post(
            "/api/jobs",
            json={
                "job_kind": "copy_verify",
                "phase": "queued",
                "root_id": "root-1",
                "items": [
                    {"stage": "copy", "relative_path": "a.mov"},
                    {"stage": "copy", "relative_path": "b.mov", "status": "failed", "retryable": True, "error_code": "read_error"},
                ],
            },
        )

        self.assertEqual(200, response.status_code, response.text)
        job = response.json()
        self.assertEqual("copy_verify", job["job_kind"])
        self.assertEqual(2, job["total_items"])

        listed = self.client.get("/api/jobs").json()
        self.assertEqual([job["job_id"]], [item["job_id"] for item in listed])

        detail = self.client.get(f"/api/jobs/{job['job_id']}").json()
        self.assertEqual(job["job_id"], detail["job_id"])

        failed_items = self.client.get(f"/api/jobs/{job['job_id']}/items?status=failed").json()
        self.assertEqual(1, len(failed_items))
        self.assertEqual("b.mov", failed_items[0]["relative_path"])

    def test_invalid_item_rolls_back_the_whole_job(self) -> None:
        missing_locator = self.client.post(
            "/api/jobs",
            json={"job_kind": "thumbnail", "root_id": "root-1", "items": [{"stage": "thumbnailing"}]},
        )
        invalid_status = self.client.post(
            "/api/jobs",
            json={
                "job_kind": "thumbnail",
                "root_id": "root-1",
                "items": [{"stage": "thumbnailing", "relative_path": "a.raw", "status": "mystery"}],
            },
        )

        self.assertEqual(400, missing_locator.status_code, missing_locator.text)
        self.assertEqual(400, invalid_status.status_code, invalid_status.text)
        count = self.conn.execute("SELECT COUNT(*) AS count FROM jobs").fetchone()["count"]
        self.assertEqual(0, count)

    def test_list_filters_are_applied_by_the_canonical_repository(self) -> None:
        scan = self.client.post("/api/jobs", json={"job_kind": "scan", "root_id": "root-1"}).json()
        self.client.post("/api/jobs", json={"job_kind": "metadata", "root_id": "root-1"})
        self.conn.execute(
            "INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path) VALUES ('root-2', 'Other', ?, ?)",
            (str(self.tmp / "other-media"), str(self.tmp / "other-sidecar")),
        )
        self.conn.commit()
        self.client.post("/api/jobs", json={"job_kind": "scan", "root_id": "root-2"})

        response = self.client.get("/api/jobs?job_kind=scan&root_id=root-1&status=queued&limit=10")

        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual([scan["job_id"]], [job["job_id"] for job in response.json()])

    def test_create_rejects_identityless_items_without_leaving_a_job(self) -> None:
        before = self.conn.execute("SELECT COUNT(*) AS count FROM jobs").fetchone()["count"]

        response = self.client.post(
            "/api/jobs",
            json={"job_kind": "thumbnail", "root_id": "root-1", "items": [{"stage": "thumbnailing"}]},
        )

        after = self.conn.execute("SELECT COUNT(*) AS count FROM jobs").fetchone()["count"]
        self.assertEqual(400, response.status_code, response.text)
        self.assertIn("asset_id or relative_path", response.text)
        self.assertEqual(before, after)

    def test_generic_copy_controls_dispatch_to_the_copy_service(self) -> None:
        job = self.client.post("/api/jobs", json={"job_kind": "copy_verify", "root_id": "root-1"}).json()

        paused = self.client.post(f"/api/jobs/{job['job_id']}/pause")
        resumed = self.client.post(f"/api/jobs/{job['job_id']}/resume")
        cancelled = self.client.post(f"/api/jobs/{job['job_id']}/cancel")

        self.assertEqual(200, paused.status_code, paused.text)
        self.assertEqual("pausing", paused.json()["status"])
        self.assertEqual(200, resumed.status_code, resumed.text)
        self.assertEqual("running", resumed.json()["status"])
        self.assertEqual(200, cancelled.status_code, cancelled.text)
        self.assertEqual("cancelling", cancelled.json()["status"])
        self.assertEqual(["pause", "resume", "cancel"], self.copy_calls)

    def test_failure_summary_retry_plan_and_retry(self) -> None:
        created = self.client.post(
            "/api/jobs",
            json={
                "job_kind": "copy_verify",
                "root_id": "root-1",
                "items": [
                    {
                        "stage": "copy",
                        "relative_path": "retry.mov",
                        "status": "failed",
                        "retryable": True,
                        "error_code": "read_error",
                        "failure_category": "read_error",
                    },
                    {
                        "stage": "copy",
                        "relative_path": "blocked.mov",
                        "status": "failed",
                        "retryable": False,
                        "error_code": "checksum_mismatch",
                        "failure_category": "checksum_mismatch",
                    },
                ],
            },
        ).json()

        summary = self.client.get(f"/api/jobs/{created['job_id']}/failure-summary").json()
        self.assertEqual(2, summary["total_failed_items"])
        self.assertEqual(1, summary["retryable_items"])
        self.assertEqual(1, summary["blocked_items"])

        plan = self.client.get(f"/api/jobs/{created['job_id']}/retry-plan").json()
        self.assertEqual("preview", plan["status"])
        self.assertEqual(1, plan["retryable_items"])

        retry = self.client.post(f"/api/jobs/{created['job_id']}/retry", json={"mode": "retry_all_retryable"}).json()
        self.assertEqual(created["job_id"], retry["retry_of_job_id"])
        retry_items = self.client.get(f"/api/jobs/{retry['job_id']}/items").json()
        self.assertEqual(["retry.mov"], [item["relative_path"] for item in retry_items])

    def test_retry_selected_requires_explicit_retryable_selection(self) -> None:
        created = self.client.post(
            "/api/jobs",
            json={
                "job_kind": "generic_boundary",
                "root_id": "root-1",
                "items": [
                    {
                        "stage": "boundary",
                        "relative_path": "retryable.mov",
                        "status": "failed",
                        "retryable": True,
                        "error_code": "read_error",
                    },
                    {
                        "stage": "boundary",
                        "relative_path": "blocked.mov",
                        "status": "failed",
                        "retryable": False,
                        "error_code": "checksum_mismatch",
                    },
                ],
            },
        ).json()
        items = self.client.get(f"/api/jobs/{created['job_id']}/items").json()
        retryable_id = next(item["item_id"] for item in items if item["relative_path"] == "retryable.mov")
        blocked_id = next(item["item_id"] for item in items if item["relative_path"] == "blocked.mov")

        empty_selection = self.client.post(f"/api/jobs/{created['job_id']}/retry", json={"mode": "retry_selected"})
        unsupported_mode = self.client.post(f"/api/jobs/{created['job_id']}/retry", json={"mode": "retry_everything"})
        retry = self.client.post(
            f"/api/jobs/{created['job_id']}/retry",
            json={"mode": "retry_selected", "item_ids": [retryable_id, blocked_id]},
        ).json()

        self.assertEqual(400, empty_selection.status_code)
        self.assertIn("retry_selected requires item_ids", empty_selection.text)
        self.assertEqual(400, unsupported_mode.status_code)
        self.assertIn("unsupported retry mode", unsupported_mode.text)
        retry_items = self.client.get(f"/api/jobs/{retry['job_id']}/items").json()
        self.assertEqual(["retryable.mov"], [item["relative_path"] for item in retry_items])

    def test_retry_without_retryable_items_is_rejected_without_hollow_job(self) -> None:
        created = self.client.post(
            "/api/jobs",
            json={
                "job_kind": "generic_boundary",
                "root_id": "root-1",
                "items": [
                    {
                        "stage": "boundary",
                        "relative_path": "conflict.mov",
                        "status": "failed",
                        "retryable": False,
                        "error_code": "destination_conflict",
                    }
                ],
            },
        ).json()

        response = self.client.post(f"/api/jobs/{created['job_id']}/retry", json={"mode": "retry_all_retryable"})
        jobs = self.client.get("/api/jobs").json()

        self.assertEqual(400, response.status_code)
        self.assertIn("no retryable failed items", response.text)
        self.assertEqual([created["job_id"]], [job["job_id"] for job in jobs])

    def test_retry_plan_preview_rejects_unsupported_or_incomplete_modes(self) -> None:
        created = self.client.post(
            "/api/jobs",
            json={
                "job_kind": "generic_boundary",
                "root_id": "root-1",
                "items": [
                    {
                        "stage": "boundary",
                        "relative_path": "retryable.mov",
                        "status": "failed",
                        "retryable": True,
                        "error_code": "read_error",
                    }
                ],
            },
        ).json()

        unsupported = self.client.get(f"/api/jobs/{created['job_id']}/retry-plan?mode=retry_everything")
        selected_without_ids = self.client.get(f"/api/jobs/{created['job_id']}/retry-plan?mode=retry_selected")

        self.assertEqual(400, unsupported.status_code)
        self.assertIn("unsupported retry mode", unsupported.text)
        self.assertEqual(400, selected_without_ids.status_code)
        self.assertIn("retry_selected requires item_ids", selected_without_ids.text)

    def test_item_actions_are_scoped_to_url_job_and_deduplicate_ids(self) -> None:
        job_a = self.client.post(
            "/api/jobs",
            json={
                "job_kind": "thumbnail",
                "root_id": "root-1",
                "items": [{"stage": "thumbnailing", "relative_path": "a.raw", "status": "failed", "retryable": True}],
            },
        ).json()
        job_b = self.client.post(
            "/api/jobs",
            json={
                "job_kind": "thumbnail",
                "root_id": "root-1",
                "items": [{"stage": "thumbnailing", "relative_path": "b.raw", "status": "failed", "retryable": True}],
            },
        ).json()
        item_b = self.client.get(f"/api/jobs/{job_b['job_id']}/items").json()[0]

        cross_job = self.client.post(
            f"/api/jobs/{job_a['job_id']}/items/ignore",
            json={"item_ids": [item_b["item_id"]]},
        )
        unchanged = self.client.get(f"/api/jobs/{job_b['job_id']}/items").json()[0]
        scoped = self.client.post(
            f"/api/jobs/{job_b['job_id']}/items/ignore",
            json={"item_ids": [item_b["item_id"], item_b["item_id"]]},
        )
        ignored = self.client.get(f"/api/jobs/{job_b['job_id']}/items").json()[0]

        self.assertEqual(404, cross_job.status_code)
        self.assertEqual("failed", unchanged["status"])
        self.assertEqual({"updated_items": 1}, scoped.json())
        self.assertEqual("ignored", ignored["status"])

    def test_retry_selected_rejects_cross_job_item_ids(self) -> None:
        job_a = self.client.post(
            "/api/jobs",
            json={
                "job_kind": "thumbnail",
                "root_id": "root-1",
                "items": [{"stage": "thumbnailing", "relative_path": "a.raw", "status": "failed", "retryable": True}],
            },
        ).json()
        job_b = self.client.post(
            "/api/jobs",
            json={
                "job_kind": "thumbnail",
                "root_id": "root-1",
                "items": [{"stage": "thumbnailing", "relative_path": "b.raw", "status": "failed", "retryable": True}],
            },
        ).json()
        item_a = self.client.get(f"/api/jobs/{job_a['job_id']}/items").json()[0]
        item_b = self.client.get(f"/api/jobs/{job_b['job_id']}/items").json()[0]

        response = self.client.post(
            f"/api/jobs/{job_a['job_id']}/retry",
            json={"mode": "retry_selected", "item_ids": [item_a["item_id"], item_b["item_id"]]},
        )
        jobs = self.client.get("/api/jobs").json()

        self.assertEqual(404, response.status_code)
        self.assertIn("job item not found for job", response.text)
        self.assertEqual([], [job for job in jobs if job.get("retry_of_job_id") == job_a["job_id"]])

    def test_retry_rejects_plan_runtime_jobs_without_executor(self) -> None:
        created = self.client.post(
            "/api/jobs",
            json={
                "job_kind": "storage_cleanup",
                "items": [
                    {
                        "stage": "storage_cleanup",
                        "relative_path": "embedding-1",
                        "status": "failed",
                        "retryable": True,
                        "error_code": "database_transient",
                    }
                ],
            },
        ).json()

        response = self.client.post(f"/api/jobs/{created['job_id']}/retry", json={"mode": "retry_all_retryable"})

        self.assertEqual(400, response.status_code)
        self.assertIn("retry is not wired", response.text)

    def test_pause_resume_cancel_controls_runtime_jobs(self) -> None:
        job = self.client.post("/api/jobs", json={"job_kind": "scan", "root_id": "root-1"}).json()

        paused = self.client.post(f"/api/jobs/{job['job_id']}/pause").json()
        self.assertEqual("pausing", paused["status"])

        resumed = self.client.post(f"/api/jobs/{job['job_id']}/resume").json()
        self.assertEqual("running", resumed["status"])

        cancelled = self.client.post(f"/api/jobs/{job['job_id']}/cancel").json()
        self.assertEqual("cancelling", cancelled["status"])

    def test_plan_runtime_jobs_reject_interactive_controls_without_mutating_state(self) -> None:
        for job_kind in ("storage_cleanup", "plugin_defined"):
            job = self.client.post("/api/jobs", json={"job_kind": job_kind, "root_id": "root-1"}).json()

            for action in ("pause", "resume", "cancel"):
                response = self.client.post(f"/api/jobs/{job['job_id']}/{action}")
                self.assertEqual(400, response.status_code, response.text)
                self.assertIn("interactive control is not supported", response.text)

            runtime_job = JobRuntimeService(self.conn).get_job(job["job_id"])
            self.assertEqual("queued", runtime_job["status"])
            events = self.conn.execute(
                "SELECT event_type FROM job_events WHERE job_id=? ORDER BY created_at, event_id",
                (job["job_id"],),
            ).fetchall()
            self.assertEqual(["created"], [row["event_type"] for row in events])

    def test_resume_terminal_job_returns_error(self) -> None:
        job = self.client.post("/api/jobs", json={"job_kind": "scan", "root_id": "root-1"}).json()
        from backend.app.domains.jobs.runtime import JobRuntimeService

        JobRuntimeService(self.conn).finish_job(job["job_id"], status="failed", error_message="boom")
        self.conn.commit()

        response = self.client.post(f"/api/jobs/{job['job_id']}/resume")

        self.assertEqual(400, response.status_code)
        self.assertIn("cannot resume", response.text)

    def test_retry_scan_dispatches_allowed_relative_paths(self) -> None:
        source = self.client.post(
            "/api/jobs",
            json={
                "job_kind": "scan",
                "root_id": "root-1",
                "options": {"include_jpegs": False, "extract_metadata": False},
                "items": [
                    {
                        "stage": "scan",
                        "relative_path": "folder/a.raw",
                        "status": "failed",
                        "retryable": True,
                        "error_code": "database_locked",
                    }
                ],
            },
        ).json()

        retry = self.client.post(f"/api/jobs/{source['job_id']}/retry", json={"mode": "retry_all_retryable"}).json()

        self.assertEqual(source["job_id"], retry["retry_of_job_id"])
        self.assertEqual(["retry-scan"], self.detached)
        self.assertEqual("scan_root", self.import_calls[0]["method"])
        self.assertEqual({"folder/a.raw"}, self.import_calls[0]["allowed_relative_paths"])
        self.assertFalse(self.import_calls[0]["include_jpegs"])

    def test_retry_thumbnail_dispatches_allowed_asset_ids(self) -> None:
        source = self.client.post(
            "/api/jobs",
            json={
                "job_kind": "thumbnail",
                "root_id": "root-1",
                "folder_path": "folder",
                "options": {"folder_path": "folder", "limit": 50, "force": True},
                "items": [
                    {
                        "stage": "thumbnailing",
                        "asset_id": "asset-a",
                        "relative_path": "folder/a.raw",
                        "status": "failed",
                        "retryable": True,
                        "error_code": "thumbnail_decode_failed",
                    }
                ],
            },
        ).json()

        retry = self.client.post(f"/api/jobs/{source['job_id']}/retry", json={"mode": "retry_all_retryable"}).json()

        self.assertEqual(source["job_id"], retry["retry_of_job_id"])
        self.assertEqual("backfill_thumbnails", self.import_calls[0]["method"])
        self.assertEqual(["asset-a"], self.import_calls[0]["allowed_asset_ids"])
        self.assertEqual(["asset-a"], self.import_calls[0]["priority_asset_ids"])
        self.assertTrue(self.import_calls[0]["force"])
        self.assertEqual(["asset-a"], json.loads(retry["options_json"])["allowed_asset_ids"])

    def test_retry_video_full_and_stage_keep_execution_and_persisted_option_semantics(self) -> None:
        cases = (
            ("video_process", None, "video_metadata", VideoProcessCommand),
            ("video_proxy", "proxy", "video_proxy", VideoStageCommand),
        )

        for item_stage, stage, phase, command_type in cases:
            with self.subTest(item_stage=item_stage):
                self.video_calls.clear()
                self.detached.clear()
                source_options = dict(VIDEO_REQUEST_VALUES)
                if stage is not None:
                    source_options = {"stage": stage, **source_options}
                source = self.client.post(
                    "/api/jobs",
                    json={
                        "job_kind": "video",
                        "phase": phase,
                        "root_id": "root-1",
                        "asset_id": "video-a",
                        "folder_path": "video",
                        "options": source_options,
                        "items": [
                            {
                                "stage": item_stage,
                                "asset_id": "video-a",
                                "relative_path": "video/a.mov",
                                "status": "failed",
                                "retryable": True,
                                "error_code": "ffmpeg_failed",
                            }
                        ],
                    },
                ).json()

                retry_response = self.client.post(
                    f"/api/jobs/{source['job_id']}/retry",
                    json={"mode": "retry_all_retryable"},
                )
                self.assertEqual(200, retry_response.status_code, retry_response.text)
                retry = retry_response.json()

                self.assertEqual(source["job_id"], retry["retry_of_job_id"])
                self.assertEqual(["retry-video"], self.detached)
                self.assertEqual(1, len(self.video_calls))
                call = self.video_calls[0]
                self.assertEqual(
                    "process_videos" if stage is None else "process_video_stage",
                    call["method"],
                )
                command = call["command"]
                self.assertIs(type(command), command_type)
                self.assertEqual(retry["job_id"], command.job_id)
                self.assertEqual("root-1", command.root_id)
                self.assertEqual("video", command.folder_path)
                self.assertIsNone(command.asset_id)
                self.assertEqual(("video-a",), command.asset_ids)
                self.assertEqual(["video-a"], command.target_asset_ids())
                self.assertIsNone(command.limit)
                for field in (
                    "force",
                    "shot_detector",
                    "cut_threshold",
                    "gradual_threshold",
                    "min_shot_frames",
                    "merge_gap_frames",
                    "sample_interval_seconds",
                    "min_segment_seconds",
                    "target_segment_seconds",
                    "max_segment_seconds",
                    "keyframes_per_segment",
                ):
                    with self.subTest(item_stage=item_stage, field=field):
                        self.assertEqual(VIDEO_REQUEST_VALUES[field], getattr(command, field))
                if stage is not None:
                    self.assertEqual(stage, command.stage)

                expected_persisted_options = {
                    **source_options,
                    "asset_ids": ["video-a"],
                }
                self.assertEqual(
                    expected_persisted_options,
                    json.loads(retry["options_json"]),
                )
                self.assertEqual(7, json.loads(retry["options_json"])["limit"])
                self.assertEqual("video-a", json.loads(retry["options_json"])["asset_id"])
                self.assertNotEqual(command.job_options(), expected_persisted_options)


if __name__ == "__main__":
    unittest.main()
