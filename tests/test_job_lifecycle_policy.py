from __future__ import annotations

from pathlib import Path
import json
import tempfile
import unittest

from backend.app.domains.jobs.job_lifecycle import (
    JOB_LIFECYCLE_TRANSITION_TABLE,
    transition_allows,
    transition_contract_for,
)
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.domains.jobs.worker_control import job_safe_boundary_decision
from backend.app.infrastructure.sqlite.database import connect_database, init_schema


class JobLifecyclePolicyTest(unittest.TestCase):
    def test_transition_policy_covers_each_worker_family_and_rejects_invalid_origins(self) -> None:
        for job_kind in ("scan", "thumbnail", "metadata", "embedding", "video", "image_cluster", "copy_verify"):
            self.assertIn(job_kind, JOB_LIFECYCLE_TRANSITION_TABLE)
            contract = transition_contract_for(job_kind)
            self.assertTrue(
                {
                    "request_pause",
                    "request_resume",
                    "request_cancel",
                    "safe_boundary_pause",
                    "safe_boundary_cancel",
                    "terminal",
                }.issubset(contract)
            )

        self.assertTrue(transition_allows("scan", "request_pause", "running"))
        self.assertTrue(transition_allows("video_stage", "safe_boundary_cancel", "cancelling"))
        self.assertTrue(transition_allows("copy_verify", "request_resume", "paused"))
        self.assertFalse(transition_allows("copy_verify", "request_pause", "completed"))

    def test_scan_and_canonical_runtime_transitions_record_their_events(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            conn = connect_database(Path(tmp) / "archive.db")
            try:
                init_schema(conn)
                conn.execute(
                    """
                    INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path)
                    VALUES ('root-1', 'Root', 'C:/Root', 'C:/Root/.archive')
                    """
                )
                runtime = JobRuntimeService(conn)
                runtime.create_job(job_id="scan-1", job_kind="embedding", root_id="root-1", phase="embedding_inference")
                runtime.start_job("scan-1", phase="embedding_inference")
                runtime.create_job(job_id="copy-1", job_kind="copy_verify", phase="copy")
                runtime.start_job("copy-1", phase="copy")
                conn.commit()

                self.assertEqual("pausing", runtime.request_pause("scan-1")["status"])
                runtime.mark_paused("scan-1")
                self.assertEqual("running", runtime.request_resume("scan-1")["status"])
                self.assertEqual("cancelling", runtime.request_cancel("scan-1")["status"])
                decision = job_safe_boundary_decision(
                    conn,
                    "scan-1",
                    phase="embedding_inference",
                    safe_boundary="worker-test-boundary",
                )
                self.assertTrue(decision["should_stop"])

                runtime.request_pause("copy-1")
                runtime.mark_paused("copy-1")
                runtime.request_resume("copy-1")
                runtime.request_cancel("copy-1")

                scan_events = [dict(row) for row in conn.execute("SELECT event_type, safe_boundary, payload_json FROM job_events WHERE job_id='scan-1'")]
                runtime_events = [row["event_type"] for row in conn.execute("SELECT event_type FROM job_events WHERE job_id='copy-1'").fetchall()]
            finally:
                conn.close()

        self.assertTrue(
            {"pause_requested", "resume_requested", "cancel_requested", "safe_boundary_cancel"}.issubset(
                {event["event_type"] for event in scan_events}
            )
        )
        boundary_event = next(event for event in scan_events if event["safe_boundary"] == "worker-test-boundary")
        self.assertEqual("embedding_inference", json.loads(boundary_event["payload_json"])["phase"])
        self.assertTrue({"pause_requested", "paused", "resume_requested", "cancel_requested"}.issubset(runtime_events))


if __name__ == "__main__":
    unittest.main()
