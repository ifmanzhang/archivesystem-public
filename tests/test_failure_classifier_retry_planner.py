from __future__ import annotations

import unittest

from backend.app.domains.jobs.failure_classifier import classify_failure
from backend.app.domains.jobs.retry_planner import build_retry_plan_preview


class FailureClassifierTest(unittest.TestCase):
    def test_status_based_copy_results_are_classified(self) -> None:
        cases = {
            "read_error": ("read_error", True, False),
            "write_error": ("write_error", True, False),
            "hash_mismatch": ("checksum_mismatch", False, True),
            "conflict": ("destination_conflict", False, True),
            "source_changed": ("source_changed", False, True),
            "skipped_unsupported": ("unsupported_media", False, False),
        }

        for status, (category, retryable, requires_user_action) in cases.items():
            with self.subTest(status=status):
                result = classify_failure(status=status)
                self.assertEqual(category, result.failure_category)
                self.assertEqual(retryable, result.retryable)
                self.assertEqual(requires_user_action, result.requires_user_action)

    def test_message_based_infrastructure_errors_are_classified(self) -> None:
        cases = {
            "database is locked": "database_transient",
            "job stopped reporting progress": "stale_heartbeat",
            "Previous local service stopped before this task finished": "worker_interrupted",
            "OpenCLIP model weights are unavailable": "model_unavailable",
            "Qdrant collection missing": "vector_store_error",
            "7zip is not available": "dependency_missing",
            "export readiness has blocking errors": "readiness_blocked",
            "import preflight plan expired": "plan_expired",
            "import preflight plan hash mismatch": "plan_changed",
            "copy hash mismatch after verify": "checksum_mismatch",
        }

        for message, category in cases.items():
            with self.subTest(message=message):
                self.assertEqual(category, classify_failure(message).failure_category)

    def test_explicit_error_code_wins(self) -> None:
        result = classify_failure("some generic message", error_code="write_error")

        self.assertEqual("write_error", result.error_code)
        self.assertTrue(result.retryable)

    def test_known_error_message_wins_over_terminal_status(self) -> None:
        result = classify_failure(
            "Previous local service stopped before this task finished",
            status="cancelled",
        )

        self.assertEqual("worker_interrupted", result.error_code)
        self.assertTrue(result.retryable)


class RetryPlannerTest(unittest.TestCase):
    def test_retry_plan_preview_buckets_items(self) -> None:
        preview = build_retry_plan_preview(
            source_job_id="job-1",
            items=[
                {"item_id": "retryable", "status": "failed", "retryable": 1},
                {"item_id": "blocked", "status": "failed", "retryable": 0},
                {"item_id": "ignored", "status": "ignored", "retryable": 1},
                {"item_id": "resolved", "status": "resolved", "retryable": 1},
            ],
        )

        self.assertEqual(4, preview["total_items"])
        self.assertEqual(1, preview["retryable_items"])
        self.assertEqual(1, preview["blocked_items"])
        self.assertEqual(2, preview["ignored_items"])
        self.assertEqual(["retryable"], preview["retryable_item_ids"])
        self.assertEqual(["blocked"], preview["blocked_item_ids"])
        self.assertEqual(["ignored", "resolved"], preview["ignored_item_ids"])


if __name__ == "__main__":
    unittest.main()
