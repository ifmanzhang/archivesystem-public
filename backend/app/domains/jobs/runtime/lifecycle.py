from __future__ import annotations

from typing import Any

from backend.app.domains.jobs.failure_classifier import classify_failure
from backend.app.domains.jobs.runtime._support import _json
from backend.app.domains.jobs.runtime.status import SETTLED_ITEM_STATUS_BY_JOB_STATUS, TERMINAL_JOB_STATUSES


_CANCELLATION_STATUSES = frozenset({"cancelling", "cancelled"})
_HEARTBEAT_JOB_STATUSES = frozenset({"queued", "running", "pausing", "paused"})


class LifecycleMixin:
    def start_job(self, job_id: str, *, phase: str | None = None, actor: str = "system") -> dict[str, Any]:
        job = self.get_job(job_id)
        previous_status = str(job["status"])
        if previous_status in {"running", "pausing"} or previous_status in TERMINAL_JOB_STATUSES:
            return job
        if previous_status == "cancelling":
            return self.finish_job(job_id, status="cancelled", phase="cancelled", actor=actor)
        if previous_status not in {"queued", "paused"}:
            raise ValueError(f"cannot start job from status {previous_status}")
        updated = self.conn.execute(
            """
            UPDATE jobs
            SET status='running',
                phase=COALESCE(?, phase),
                started_at=COALESCE(started_at, CURRENT_TIMESTAMP),
                paused_at=NULL,
                last_heartbeat_at=CURRENT_TIMESTAMP
            WHERE job_id=? AND status=?
            """,
            (phase, job_id, previous_status),
        )
        if updated.rowcount == 1:
            self._record_event(
                job_id,
                "started",
                previous_status=previous_status,
                next_status="running",
                actor=actor,
                payload={"phase": phase},
            )
            return self.get_job(job_id)

        current = self.get_job(job_id)
        if current["status"] == "cancelling":
            return self.finish_job(job_id, status="cancelled", phase="cancelled", actor=actor)
        return current

    def heartbeat(
        self,
        job_id: str,
        *,
        phase: str | None = None,
        progress: dict[str, Any] | None = None,
        processed_items: int | None = None,
        success_items: int | None = None,
        failed_items: int | None = None,
        skipped_items: int | None = None,
        total_items: int | None = None,
    ) -> dict[str, Any]:
        job = self.get_job(job_id)
        previous_status = str(job["status"])
        if previous_status not in _HEARTBEAT_JOB_STATUSES:
            return job
        updates = [
            "last_heartbeat_at=CURRENT_TIMESTAMP",
            "phase=COALESCE(?, phase)",
            "progress_json=COALESCE(?, progress_json)",
        ]
        params: list[Any] = [phase, _json(progress)]
        for column, value in (
            ("processed_items", processed_items),
            ("success_items", success_items),
            ("failed_items", failed_items),
            ("skipped_items", skipped_items),
            ("total_items", total_items),
        ):
            if value is not None:
                updates.append(f"{column}=?")
                params.append(max(0, int(value)))
        params.extend((job_id, previous_status))
        updated = self.conn.execute(
            f"UPDATE jobs SET {', '.join(updates)} WHERE job_id=? AND status=?",
            params,
        )
        if updated.rowcount != 1:
            return self.get_job(job_id)
        return self.get_job(job_id)

    def request_pause(self, job_id: str, *, actor: str = "user") -> dict[str, Any]:
        return self._request_status(
            job_id,
            allowed={"queued", "running"},
            idempotent={"pausing", "paused"},
            next_status="pausing",
            event_type="pause_requested",
            actor=actor,
        )

    def mark_paused(self, job_id: str, *, actor: str = "system") -> dict[str, Any]:
        job = self.get_job(job_id)
        previous_status = str(job["status"])
        if previous_status == "paused":
            return job
        if previous_status != "pausing":
            if previous_status == "running" or previous_status in _CANCELLATION_STATUSES | TERMINAL_JOB_STATUSES:
                return job
            raise ValueError(f"cannot mark paused from status {previous_status}")
        updated = self.conn.execute(
            """
            UPDATE jobs
            SET status='paused',
                phase='paused',
                paused_at=COALESCE(paused_at, CURRENT_TIMESTAMP),
                last_heartbeat_at=CURRENT_TIMESTAMP
            WHERE job_id=? AND status=?
            """,
            (job_id, previous_status),
        )
        if updated.rowcount == 1:
            self._record_event(
                job_id,
                "paused",
                previous_status=previous_status,
                next_status="paused",
                actor=actor,
            )
            return self.get_job(job_id)

        current = self.get_job(job_id)
        if current["status"] == "cancelling":
            return self.finish_job(job_id, status="cancelled", phase="cancelled", actor=actor)
        return current

    def request_resume(self, job_id: str, *, actor: str = "user") -> dict[str, Any]:
        job = self.get_job(job_id)
        if job["status"] not in {"paused", "pausing"}:
            raise ValueError(f"cannot resume job from status {job['status']}")

        while True:
            previous_status = str(job["status"])
            updated = self.conn.execute(
                """
                UPDATE jobs
                SET status='running',
                    paused_at=NULL,
                    started_at=COALESCE(started_at, CURRENT_TIMESTAMP),
                    last_heartbeat_at=CURRENT_TIMESTAMP
                WHERE job_id=? AND status=?
                """,
                (job_id, previous_status),
            )
            if updated.rowcount == 1:
                self._record_event(
                    job_id,
                    "resume_requested",
                    previous_status=previous_status,
                    next_status="running",
                    actor=actor,
                )
                return self.get_job(job_id)

            job = self.get_job(job_id)
            if job["status"] in {"paused", "pausing"}:
                continue
            return job

    def request_cancel(self, job_id: str, *, actor: str = "user") -> dict[str, Any]:
        return self._request_status(
            job_id,
            allowed={"queued", "running", "pausing", "paused"},
            idempotent=set(_CANCELLATION_STATUSES),
            next_status="cancelling",
            event_type="cancel_requested",
            actor=actor,
        )

    def finish_job(
        self,
        job_id: str,
        *,
        status: str = "completed",
        phase: str | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        failure_category: str | None = None,
        severity: str | None = None,
        retryable: bool | None = None,
        requires_user_action: bool | None = None,
        actor: str = "system",
    ) -> dict[str, Any]:
        if status not in TERMINAL_JOB_STATUSES:
            raise ValueError(f"job terminal status required: {status}")

        requested_failure = {
            "error_code": error_code,
            "error_message": error_message,
            "failure_category": failure_category,
            "severity": severity,
            "retryable": retryable,
            "requires_user_action": requires_user_action,
        }
        job = self.get_job(job_id)
        while True:
            current_status = str(job["status"])
            if current_status in TERMINAL_JOB_STATUSES:
                if current_status == status or current_status == "cancelled":
                    return job
                raise ValueError(f"cannot change terminal job from {current_status} to {status}")

            target_status = "cancelled" if current_status == "cancelling" else status
            target_phase = "cancelled" if target_status == "cancelled" and status != "cancelled" else phase
            if current_status == "queued" and target_status in {"completed", "completed_with_errors"}:
                raise ValueError(f"cannot finish queued job as {target_status}")

            failure = _terminal_failure_details(
                target_status,
                {} if target_status != status else requested_failure,
            )
            updated = self.conn.execute(
                """
                UPDATE jobs
                SET status=?,
                    phase=COALESCE(?, phase),
                    error_code=COALESCE(?, error_code),
                    error_message=COALESCE(?, error_message),
                    failure_category=COALESCE(?, failure_category),
                    severity=COALESCE(?, severity),
                    retryable=COALESCE(?, retryable),
                    requires_user_action=COALESCE(?, requires_user_action),
                    finished_at=CURRENT_TIMESTAMP,
                    last_heartbeat_at=CURRENT_TIMESTAMP
                WHERE job_id=? AND status=?
                """,
                (
                    target_status,
                    target_phase,
                    failure["error_code"],
                    failure["error_message"],
                    failure["failure_category"],
                    failure["severity"],
                    _optional_bool(failure["retryable"]),
                    _optional_bool(failure["requires_user_action"]),
                    job_id,
                    current_status,
                ),
            )
            if updated.rowcount != 1:
                job = self.get_job(job_id)
                continue

            self.settle_unfinished_items(
                job_id,
                job_status=target_status,
                error_message=failure["error_message"],
                error_code=failure["error_code"],
                failure_category=failure["failure_category"],
                severity=failure["severity"],
                retryable=failure["retryable"],
                requires_user_action=failure["requires_user_action"],
            )
            self._refresh_job_counts(job_id)
            self._record_event(
                job_id,
                target_status,
                previous_status=current_status,
                next_status=target_status,
                actor=actor,
            )
            return self.get_job(job_id)

    def fail_job(self, job_id: str, error: Exception | str, *, actor: str = "system", **failure: Any) -> dict[str, Any]:
        job = self.get_job(job_id)
        if job["status"] in TERMINAL_JOB_STATUSES:
            return job
        classification = classify_failure(error, error_code=failure.get("error_code"))
        for key, value in classification.as_update().items():
            failure.setdefault(key, value)
        try:
            return self.finish_job(job_id, status="failed", phase="failed", error_message=str(error), actor=actor, **failure)
        except ValueError:
            current = self.get_job(job_id)
            if current["status"] in TERMINAL_JOB_STATUSES:
                return current
            raise

    def _request_status(
        self,
        job_id: str,
        *,
        allowed: set[str],
        idempotent: set[str],
        next_status: str,
        event_type: str,
        actor: str,
    ) -> dict[str, Any]:
        job = self.get_job(job_id)
        if job["status"] in idempotent:
            return job
        if job["status"] not in allowed:
            raise ValueError(f"cannot {event_type} from status {job['status']}")

        while True:
            previous_status = str(job["status"])
            updated = self.conn.execute(
                """
                UPDATE jobs
                SET status=?,
                    phase=CASE WHEN ?='cancelling' THEN 'cancelling' ELSE phase END,
                    last_heartbeat_at=CURRENT_TIMESTAMP
                WHERE job_id=? AND status=?
                """,
                (next_status, next_status, job_id, previous_status),
            )
            if updated.rowcount == 1:
                self._record_event(
                    job_id,
                    event_type,
                    previous_status=previous_status,
                    next_status=next_status,
                    actor=actor,
                )
                return self.get_job(job_id)

            job = self.get_job(job_id)
            if job["status"] in idempotent:
                return job
            if job["status"] in allowed:
                continue
            return job


def _terminal_failure_details(status: str, supplied: dict[str, Any]) -> dict[str, Any]:
    details = {
        "error_code": supplied.get("error_code"),
        "error_message": supplied.get("error_message"),
        "failure_category": supplied.get("failure_category"),
        "severity": supplied.get("severity"),
        "retryable": supplied.get("retryable"),
        "requires_user_action": supplied.get("requires_user_action"),
    }
    target_item_status = SETTLED_ITEM_STATUS_BY_JOB_STATUS.get(status)
    if target_item_status and target_item_status != "succeeded":
        classification = classify_failure(
            details["error_message"],
            status=status,
            error_code=details["error_code"],
        )
        details["error_code"] = details["error_code"] or classification.error_code
        details["failure_category"] = details["failure_category"] or classification.failure_category
        details["severity"] = details["severity"] or classification.severity
        if details["retryable"] is None:
            details["retryable"] = classification.retryable
        if details["requires_user_action"] is None:
            details["requires_user_action"] = classification.requires_user_action
    return details


def _optional_bool(value: Any) -> int | None:
    if value is None:
        return None
    return 1 if value else 0


__all__ = ["LifecycleMixin"]
