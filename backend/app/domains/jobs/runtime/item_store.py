from __future__ import annotations

from typing import Any, Iterable

from backend.app.core.errors import NotFoundError
from backend.app.core.ids import new_id
from backend.app.domains.jobs.runtime._support import _json
from backend.app.domains.jobs.runtime.status import ACTIVE_ITEM_STATUSES, TERMINAL_ITEM_STATUSES


class ItemStoreMixin:
    def add_items(self, job_id: str, stage: str, items: Iterable[dict[str, Any]], *, actor: str = "system") -> list[dict[str, Any]]:
        self.get_job(job_id)
        validated: list[dict[str, Any]] = []
        for raw_item in items:
            item = dict(raw_item)
            asset_id = str(item.get("asset_id") or "").strip() or None
            relative_path = str(item.get("relative_path") or "").strip() or None
            if asset_id is not None and relative_path is None:
                asset = self.conn.execute(
                    "SELECT relative_path FROM assets WHERE asset_id=?",
                    (asset_id,),
                ).fetchone()
                if asset is not None:
                    relative_path = str(asset["relative_path"] or "").strip() or None
            if asset_id is None and relative_path is None:
                raise ValueError("job item requires asset_id or relative_path")
            status = str(item.get("status") or "pending")
            if status not in ACTIVE_ITEM_STATUSES | TERMINAL_ITEM_STATUSES:
                raise ValueError(f"unsupported job item status: {status}")
            item["asset_id"] = asset_id
            item["relative_path"] = relative_path
            item["status"] = status
            validated.append(item)
        created: list[dict[str, Any]] = []
        for item in validated:
            item_id = new_id()
            status = str(item.get("status") or "pending")
            parent_statuses = "'queued', 'running', 'pausing', 'cancelling'" if status in TERMINAL_ITEM_STATUSES else "'queued', 'running', 'pausing'"
            cursor = self.conn.execute(
                f"""
                INSERT OR IGNORE INTO job_items(
                  item_id, job_id, stage, status, asset_id, relative_path, source_json,
                  attempt_index, total_units, processed_units, bytes_total, bytes_processed,
                  error_code, error_message, failure_category, severity, retryable,
                  requires_user_action, diagnostic_json
                )
                SELECT ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                WHERE EXISTS (
                  SELECT 1
                  FROM jobs
                  WHERE job_id=?
                    AND status IN ({parent_statuses})
                )
                """,
                (
                    item_id,
                    job_id,
                    stage,
                    status,
                    item.get("asset_id"),
                    item.get("relative_path"),
                    _json(item.get("source")),
                    max(1, int(item.get("attempt_index") or 1)),
                    max(0, int(item.get("total_units") or 0)),
                    max(0, int(item.get("processed_units") or 0)),
                    max(0, int(item.get("bytes_total") or 0)),
                    max(0, int(item.get("bytes_processed") or 0)),
                    item.get("error_code"),
                    item.get("error_message"),
                    item.get("failure_category"),
                    item.get("severity"),
                    1 if item.get("retryable") else 0,
                    1 if item.get("requires_user_action") else 0,
                    _json(item.get("diagnostic")),
                    job_id,
                ),
            )
            if int(cursor.rowcount or 0) == 0:
                existing = self.find_item(
                    job_id,
                    stage=stage,
                    asset_id=item.get("asset_id"),
                    relative_path=item.get("relative_path"),
                )
                if existing is None and item.get("relative_path"):
                    existing = self.find_item(
                        job_id,
                        stage=stage,
                        relative_path=item.get("relative_path"),
                    )
                if existing is not None:
                    created.append(existing)
                    continue
                parent = self.get_job(job_id)
                raise ValueError(f"cannot add items to job in status {parent['status']}")
            if status == "running":
                self.conn.execute("UPDATE job_items SET started_at=CURRENT_TIMESTAMP WHERE item_id=?", (item_id,))
            if status in TERMINAL_ITEM_STATUSES:
                self.conn.execute("UPDATE job_items SET finished_at=CURRENT_TIMESTAMP WHERE item_id=?", (item_id,))
            self._record_event(
                job_id,
                "item_created",
                item_id=item_id,
                next_status=status,
                actor=actor,
                payload={"stage": stage, "relative_path": item.get("relative_path"), "asset_id": item.get("asset_id")},
            )
            created.append(self.get_item(item_id))
        self._refresh_job_counts(job_id)
        return created

    def get_item(self, item_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM job_items WHERE item_id=?", (item_id,)).fetchone()
        if not row:
            raise NotFoundError("job item not found")
        return dict(row)

    def find_item(
        self,
        job_id: str,
        *,
        stage: str,
        asset_id: str | None = None,
        relative_path: str | None = None,
    ) -> dict[str, Any] | None:
        params: list[Any] = [job_id, stage]
        locator_clause = ""
        if asset_id:
            locator_clause = "AND asset_id=?"
            params.append(asset_id)
        elif relative_path:
            locator_clause = "AND relative_path=?"
            params.append(relative_path)
        else:
            return None
        row = self.conn.execute(
            f"""
            SELECT *
            FROM job_items
            WHERE job_id=?
              AND stage=?
              {locator_clause}
            LIMIT 1
            """,
            params,
        ).fetchone()
        return dict(row) if row else None

    def list_items(self, job_id: str, *, status: str | None = None) -> list[dict[str, Any]]:
        params: list[Any] = [job_id]
        status_clause = ""
        if status:
            status_clause = "AND status=?"
            params.append(status)
        rows = self.conn.execute(
            f"""
            SELECT *
            FROM job_items
            WHERE job_id=? {status_clause}
            ORDER BY created_at, item_id
            """,
            params,
        ).fetchall()
        return [dict(row) for row in rows]

    def update_item(
        self,
        item_id: str,
        *,
        status: str,
        error_code: str | None = None,
        error_message: str | None = None,
        failure_category: str | None = None,
        severity: str | None = None,
        retryable: bool | None = None,
        requires_user_action: bool | None = None,
        diagnostic: dict[str, Any] | None = None,
        processed_units: int | None = None,
        total_units: int | None = None,
        bytes_processed: int | None = None,
        actor: str = "system",
    ) -> dict[str, Any]:
        item = self.get_item(item_id)
        if status not in ACTIVE_ITEM_STATUSES | TERMINAL_ITEM_STATUSES:
            raise ValueError(f"unsupported job item status: {status}")
        reconciliation = status in {"ignored", "resolved"}
        if item["status"] in TERMINAL_ITEM_STATUSES and item["status"] != status and not reconciliation:
            return item
        if not reconciliation and self.get_job(item["job_id"])["status"] not in {"queued", "running", "pausing"}:
            return self.get_item(item_id)
        updates = [
            "status=?",
            "started_at=CASE WHEN started_at IS NULL AND ?='running' THEN CURRENT_TIMESTAMP ELSE started_at END",
            "finished_at=CASE WHEN ? IN ('succeeded', 'failed', 'skipped', 'cancelled', 'ignored', 'resolved') THEN COALESCE(finished_at, CURRENT_TIMESTAMP) ELSE finished_at END",
        ]
        params: list[Any] = [status, status, status]
        optional_values = {
            "error_code": error_code,
            "error_message": error_message,
            "failure_category": failure_category,
            "severity": severity,
            "diagnostic_json": _json(diagnostic) if diagnostic is not None else None,
        }
        for column, value in optional_values.items():
            if value is not None:
                updates.append(f"{column}=?")
                params.append(value)
        if retryable is not None:
            updates.append("retryable=?")
            params.append(1 if retryable else 0)
        if requires_user_action is not None:
            updates.append("requires_user_action=?")
            params.append(1 if requires_user_action else 0)
        if processed_units is not None:
            updates.append("processed_units=?")
            params.append(max(0, int(processed_units)))
        if total_units is not None:
            updates.append("total_units=?")
            params.append(max(0, int(total_units)))
        if bytes_processed is not None:
            updates.append("bytes_processed=?")
            params.append(max(0, int(bytes_processed)))
        params.extend((item_id, item["status"]))
        parent_guard = "" if reconciliation else "AND EXISTS (SELECT 1 FROM jobs WHERE jobs.job_id=job_items.job_id AND jobs.status IN ('queued', 'running', 'pausing'))"
        updated = self.conn.execute(
            f"UPDATE job_items SET {', '.join(updates)} WHERE item_id=? AND status=? {parent_guard}",
            params,
        )
        if updated.rowcount != 1:
            return self.get_item(item_id)
        if item["status"] != status:
            self._record_event(
                item["job_id"],
                f"item_{status}",
                item_id=item_id,
                previous_status=item["status"],
                next_status=status,
                actor=actor,
            )
        self._refresh_job_counts(item["job_id"])
        return self.get_item(item_id)

    def update_item_progress(
        self,
        item_id: str,
        *,
        processed_units: int | None = None,
        bytes_processed: int | None = None,
    ) -> dict[str, Any]:
        item = self.get_item(item_id)
        if item["status"] not in ACTIVE_ITEM_STATUSES:
            return item
        if self.get_job(item["job_id"])["status"] not in {"queued", "running", "pausing"}:
            return self.get_item(item_id)
        updates = ["started_at=COALESCE(started_at, CURRENT_TIMESTAMP)"]
        params: list[Any] = []
        if processed_units is not None:
            updates.append("processed_units=?")
            params.append(max(0, int(processed_units)))
        if bytes_processed is not None:
            updates.append("bytes_processed=?")
            params.append(max(0, int(bytes_processed)))
        params.extend((item_id, item["status"]))
        updated = self.conn.execute(
            f"""
            UPDATE job_items
            SET {', '.join(updates)}
            WHERE item_id=?
              AND status=?
              AND EXISTS (
                SELECT 1
                FROM jobs
                WHERE jobs.job_id=job_items.job_id
                  AND jobs.status IN ('queued', 'running', 'pausing')
              )
            """,
            params,
        )
        if updated.rowcount != 1:
            return self.get_item(item_id)
        self.conn.execute(
            """
            UPDATE jobs
            SET last_heartbeat_at=CURRENT_TIMESTAMP
            WHERE job_id=?
              AND status IN ('queued', 'running', 'pausing')
            """,
            (item["job_id"],),
        )
        return self.get_item(item_id)


__all__ = ["ItemStoreMixin"]
