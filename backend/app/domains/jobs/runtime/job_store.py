from __future__ import annotations

from typing import Any

from backend.app.core.ids import new_id
from backend.app.domains.jobs.runtime._support import _json, _row_dict


class JobStoreMixin:
    def create_job(
        self,
        *,
        job_id: str | None = None,
        job_kind: str,
        phase: str = "queued",
        root_id: str | None = None,
        asset_id: str | None = None,
        folder_path: str | None = None,
        scope: dict[str, Any] | None = None,
        options: dict[str, Any] | None = None,
        total_items: int = 0,
        retry_of_job_id: str | None = None,
        attempt_index: int = 1,
        retry_policy: dict[str, Any] | None = None,
        progress: dict[str, Any] | None = None,
        report_path: str | None = None,
        result_path: str | None = None,
        actor: str = "system",
    ) -> dict[str, Any]:
        job_id = job_id or new_id()
        existing = self.conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        if existing:
            if str(existing["job_kind"]) != job_kind:
                raise ValueError(f"job_id already belongs to job kind {existing['job_kind']}")
            if root_id is not None and existing["root_id"] != root_id:
                raise ValueError("job_id already belongs to a different root")
            if asset_id is not None and existing["asset_id"] != asset_id:
                raise ValueError("job_id already belongs to a different asset")
            return dict(existing)
        self.conn.execute(
            """
            INSERT INTO jobs(
              job_id, job_kind, status, phase, root_id, asset_id, folder_path,
              scope_json, options_json, total_items, progress_json, retry_of_job_id, attempt_index,
              retry_policy_json, report_path, result_path
            )
            VALUES (?, ?, 'queued', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                job_kind,
                phase or "queued",
                root_id,
                asset_id,
                folder_path,
                _json(scope),
                _json(options),
                max(0, int(total_items or 0)),
                _json(progress),
                retry_of_job_id,
                max(1, int(attempt_index or 1)),
                _json(retry_policy),
                report_path,
                result_path,
            ),
        )
        self._record_event(job_id, "created", next_status="queued", actor=actor, payload={"phase": phase})
        return self.get_job(job_id)

    def get_job(self, job_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        return _row_dict(row)

    def job_exists(self, job_id: str) -> bool:
        return bool(self.conn.execute("SELECT 1 FROM jobs WHERE job_id=?", (job_id,)).fetchone())

    def list_jobs(
        self,
        *,
        limit: int = 50,
        status: str | None = None,
        job_kind: str | None = None,
        root_id: str | None = None,
    ) -> list[dict[str, Any]]:
        params: list[Any] = []
        clauses: list[str] = []
        if status:
            clauses.append("status=?")
            params.append(status)
        if job_kind:
            clauses.append("job_kind=?")
            params.append(job_kind)
        if root_id:
            clauses.append("root_id=?")
            params.append(root_id)
        where_clause = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        active_priority = (
            ""
            if status
            else "CASE WHEN status IN ('queued', 'running', 'pausing', 'paused', 'cancelling') THEN 0 ELSE 1 END,"
        )
        params.append(max(1, min(int(limit or 50), 500)))
        rows = self.conn.execute(
            f"""
            SELECT *
            FROM jobs
            {where_clause}
            ORDER BY {active_priority}
                     datetime(COALESCE(finished_at, started_at, queued_at, created_at)) DESC,
                     created_at DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
        return [dict(row) for row in rows]

    def active_root_job(
        self,
        root_id: str,
        *,
        job_kind: str | None = None,
        exclude_job_id: str | None = None,
    ) -> dict[str, Any] | None:
        params: list[Any] = [root_id]
        kind_clause = "AND job_kind<>'copy_verify'"
        if job_kind:
            kind_clause = "AND job_kind=?"
            params.append(job_kind)
        exclude_clause = ""
        if exclude_job_id:
            exclude_clause = "AND job_id<>?"
            params.append(exclude_job_id)
        row = self.conn.execute(
            f"""
            SELECT *
            FROM jobs
            WHERE root_id=?
              AND status IN ('queued', 'running', 'pausing', 'paused', 'cancelling')
              {kind_clause}
              {exclude_clause}
            ORDER BY datetime(COALESCE(queued_at, started_at, created_at)), job_id
            LIMIT 1
            """,
            params,
        ).fetchone()
        return dict(row) if row else None

    def set_job_counts(
        self,
        job_id: str,
        *,
        total_items: int | None = None,
        processed_items: int | None = None,
        success_items: int | None = None,
        failed_items: int | None = None,
        skipped_items: int | None = None,
        progress: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.get_job(job_id)
        updates: list[str] = []
        params: list[Any] = []
        for column, value in (
            ("total_items", total_items),
            ("processed_items", processed_items),
            ("success_items", success_items),
            ("failed_items", failed_items),
            ("skipped_items", skipped_items),
        ):
            if value is not None:
                updates.append(f"{column}=?")
                params.append(max(0, int(value)))
        if progress is not None:
            updates.append("progress_json=?")
            params.append(_json(progress))
        if not updates:
            return self.get_job(job_id)
        params.append(job_id)
        self.conn.execute(f"UPDATE jobs SET {', '.join(updates)} WHERE job_id=?", params)
        return self.get_job(job_id)

    def set_job_artifacts(
        self,
        job_id: str,
        *,
        report_path: str | None = None,
        result_path: str | None = None,
        actor: str = "system",
    ) -> dict[str, Any]:
        self.get_job(job_id)
        updated = self.conn.execute(
            """
            UPDATE jobs
            SET report_path=COALESCE(?, report_path),
                result_path=COALESCE(?, result_path)
            WHERE job_id=?
              AND (
                (? IS NOT NULL AND report_path IS NOT ?)
                OR (? IS NOT NULL AND result_path IS NOT ?)
              )
            """,
            (report_path, result_path, job_id, report_path, report_path, result_path, result_path),
        )
        if updated.rowcount != 1:
            return self.get_job(job_id)
        self._record_event(job_id, "artifacts_updated", actor=actor, payload={"report_path": report_path, "result_path": result_path})
        return self.get_job(job_id)

    def configure_job(
        self,
        job_id: str,
        *,
        phase: str | None = None,
        root_id: str | None = None,
        asset_id: str | None = None,
        folder_path: str | None = None,
        scope: dict[str, Any] | None = None,
        options: dict[str, Any] | None = None,
        retry_of_job_id: str | None = None,
        attempt_index: int | None = None,
        retry_policy: dict[str, Any] | None = None,
        progress: dict[str, Any] | None = None,
        actor: str = "system",
    ) -> dict[str, Any]:
        self.get_job(job_id)
        updates: list[str] = []
        params: list[Any] = []
        optional_text = {
            "phase": phase,
            "root_id": root_id,
            "asset_id": asset_id,
            "folder_path": folder_path,
            "retry_of_job_id": retry_of_job_id,
        }
        for column, value in optional_text.items():
            if value is not None:
                updates.append(f"{column}=?")
                params.append(value)
        if scope is not None:
            updates.append("scope_json=?")
            params.append(_json(scope))
        if options is not None:
            updates.append("options_json=?")
            params.append(_json(options))
        if attempt_index is not None:
            updates.append("attempt_index=?")
            params.append(max(1, int(attempt_index)))
        if retry_policy is not None:
            updates.append("retry_policy_json=?")
            params.append(_json(retry_policy))
        if progress is not None:
            updates.append("progress_json=?")
            params.append(_json(progress))
        if not updates:
            return self.get_job(job_id)
        params.append(job_id)
        self.conn.execute(f"UPDATE jobs SET {', '.join(updates)} WHERE job_id=?", params)
        self._record_event(
            job_id,
            "configured",
            actor=actor,
            payload={
                "phase": phase,
                "root_id": root_id,
                "asset_id": asset_id,
                "folder_path": folder_path,
                "scope": scope,
                "options": options,
                "retry_of_job_id": retry_of_job_id,
                "attempt_index": attempt_index,
            },
        )
        return self.get_job(job_id)


__all__ = ["JobStoreMixin"]
