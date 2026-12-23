from __future__ import annotations

import json
from typing import Any

from backend.app.core.errors import NotFoundError
from backend.app.core.ids import new_id
from backend.app.domains.jobs.retry_planner import build_retry_plan_preview, retry_policy_payload
from backend.app.domains.jobs.runtime._support import _json_dict


class RetryServiceMixin:
    def plan_retry(
        self,
        source_job_id: str,
        *,
        mode: str = "retry_all_retryable",
        item_ids: list[str] | None = None,
        policy: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.get_job(source_job_id)
        if mode not in {"retry_all_retryable", "retry_selected"}:
            raise ValueError(f"unsupported retry mode: {mode}")
        if mode == "retry_selected" and not item_ids:
            raise ValueError("retry_selected requires item_ids")
        self._validate_item_ids_for_job(source_job_id, item_ids)
        candidates = self._retry_candidate_items(source_job_id, item_ids=item_ids)
        preview = build_retry_plan_preview(source_job_id=source_job_id, items=candidates, mode=mode)
        if int(preview["retryable_items"] or 0) <= 0:
            raise ValueError("no retryable failed items")
        retry_plan_id = new_id()
        payload = retry_policy_payload(candidates, extra=policy)
        self.conn.execute(
            """
            INSERT INTO job_retry_plans(
              retry_plan_id, source_job_id, status, mode, total_items,
              retryable_items, blocked_items, ignored_items, policy_json
            )
            VALUES (?, ?, 'planned', ?, ?, ?, ?, ?, ?)
            """,
            (
                retry_plan_id,
                source_job_id,
                mode,
                preview["total_items"],
                preview["retryable_items"],
                preview["blocked_items"],
                preview["ignored_items"],
                _json_dict(payload),
            ),
        )
        self._record_event(
            source_job_id,
            "retry_planned",
            payload={"retry_plan_id": retry_plan_id, "mode": mode, **payload},
        )
        return self.get_retry_plan(retry_plan_id)

    def retry_plan_preview(
        self,
        source_job_id: str,
        *,
        mode: str = "retry_all_retryable",
        item_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        self.get_job(source_job_id)
        if mode not in {"retry_all_retryable", "retry_selected"}:
            raise ValueError(f"unsupported retry mode: {mode}")
        if mode == "retry_selected" and not item_ids:
            raise ValueError("retry_selected requires item_ids")
        self._validate_item_ids_for_job(source_job_id, item_ids)
        candidates = self._retry_candidate_items(source_job_id, item_ids=item_ids)
        return build_retry_plan_preview(source_job_id=source_job_id, items=candidates, mode=mode)

    def failure_summary(self, job_id: str) -> dict[str, Any]:
        self.get_job(job_id)
        rows = self.conn.execute(
            """
            SELECT
              COALESCE(failure_category, error_code, status) AS bucket,
              status,
              retryable,
              requires_user_action,
              severity,
              COUNT(*) AS count
            FROM job_items
            WHERE job_id=?
              AND status IN ('failed', 'cancelled', 'ignored', 'resolved')
            GROUP BY bucket, status, retryable, requires_user_action, severity
            ORDER BY count DESC, bucket
            """,
            (job_id,),
        ).fetchall()
        retryable = 0
        blocked = 0
        needs_user = 0
        ignored = 0
        resolved = 0
        buckets: list[dict[str, Any]] = []
        for row in rows:
            count = int(row["count"] or 0)
            status = str(row["status"] or "")
            is_retryable = bool(row["retryable"])
            requires_user_action = bool(row["requires_user_action"])
            if status == "ignored":
                ignored += count
            elif status == "resolved":
                resolved += count
            elif is_retryable:
                retryable += count
            else:
                blocked += count
            if requires_user_action:
                needs_user += count
            buckets.append(
                {
                    "bucket": row["bucket"],
                    "status": status,
                    "retryable": is_retryable,
                    "requires_user_action": requires_user_action,
                    "severity": row["severity"],
                    "count": count,
                }
            )
        return {
            "job_id": job_id,
            "total_failed_items": sum(int(row["count"] or 0) for row in rows if row["status"] == "failed"),
            "retryable_items": retryable,
            "blocked_items": blocked,
            "requires_user_action_items": needs_user,
            "ignored_items": ignored,
            "resolved_items": resolved,
            "buckets": buckets,
        }

    def start_retry(self, retry_plan_id: str, *, actor: str = "system") -> dict[str, Any]:
        plan = self.get_retry_plan(retry_plan_id)
        if plan["status"] != "planned":
            raise ValueError(f"retry plan is not executable: {plan['status']}")
        source = self.get_job(plan["source_job_id"])
        policy = json.loads(plan["policy_json"] or "{}")
        retry_job = self.create_job(
            job_kind=source["job_kind"],
            phase="queued",
            root_id=source["root_id"],
            asset_id=source["asset_id"],
            folder_path=source["folder_path"],
            scope=json.loads(source["scope_json"] or "{}"),
            options=json.loads(source["options_json"] or "{}"),
            retry_of_job_id=source["job_id"],
            attempt_index=int(source["attempt_index"] or 1) + 1,
            retry_policy=policy,
            actor=actor,
        )
        retryable_ids = set(policy.get("retryable_item_ids") or [])
        retry_items = [item for item in self._retry_candidate_items(source["job_id"], item_ids=list(retryable_ids)) if item["item_id"] in retryable_ids]
        self.add_items(
            retry_job["job_id"],
            "retry",
            [
                {
                    "asset_id": item["asset_id"],
                    "relative_path": item["relative_path"],
                    "source": {"source_item_id": item["item_id"], "source_job_id": source["job_id"]},
                    "attempt_index": retry_job["attempt_index"],
                }
                for item in retry_items
            ],
            actor=actor,
        )
        self.conn.execute(
            "UPDATE job_retry_plans SET status='executed', executed_at=CURRENT_TIMESTAMP WHERE retry_plan_id=?",
            (retry_plan_id,),
        )
        self._record_event(
            source["job_id"],
            "retry_started",
            actor=actor,
            payload={"retry_plan_id": retry_plan_id, "retry_job_id": retry_job["job_id"]},
        )
        return retry_job

    def mark_retry_plan_executed(self, retry_plan_id: str, retry_job_id: str, *, actor: str = "system") -> dict[str, Any]:
        plan = self.get_retry_plan(retry_plan_id)
        if plan["status"] != "planned":
            raise ValueError(f"retry plan is not executable: {plan['status']}")
        self.conn.execute(
            "UPDATE job_retry_plans SET status='executed', executed_at=CURRENT_TIMESTAMP WHERE retry_plan_id=?",
            (retry_plan_id,),
        )
        self._record_event(
            plan["source_job_id"],
            "retry_started",
            actor=actor,
            payload={"retry_plan_id": retry_plan_id, "retry_job_id": retry_job_id},
        )
        return self.get_retry_plan(retry_plan_id)

    def get_retry_plan(self, retry_plan_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM job_retry_plans WHERE retry_plan_id=?", (retry_plan_id,)).fetchone()
        if not row:
            raise NotFoundError("retry plan not found")
        return dict(row)


__all__ = ["RetryServiceMixin"]
