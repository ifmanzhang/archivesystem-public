from __future__ import annotations

from typing import Any

from backend.app.core.ids import new_id
from backend.app.domains.jobs.runtime._support import _json


class EventStoreMixin:
    def record_event(
        self,
        job_id: str,
        event_type: str,
        *,
        item_id: str | None = None,
        previous_status: str | None = None,
        next_status: str | None = None,
        actor: str = "system",
        safe_boundary: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.get_job(job_id)
        return self._record_event(
            job_id,
            event_type,
            item_id=item_id,
            previous_status=previous_status,
            next_status=next_status,
            actor=actor,
            safe_boundary=safe_boundary,
            payload=payload,
        )

    def _record_event(
        self,
        job_id: str,
        event_type: str,
        *,
        item_id: str | None = None,
        previous_status: str | None = None,
        next_status: str | None = None,
        actor: str = "system",
        safe_boundary: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        event_id = new_id()
        self.conn.execute(
            """
            INSERT INTO job_events(
              event_id, job_id, item_id, event_type, previous_status,
              next_status, actor, safe_boundary, payload_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                job_id,
                item_id,
                event_type,
                previous_status,
                next_status,
                actor,
                safe_boundary,
                _json(payload),
            ),
        )
        row = self.conn.execute("SELECT * FROM job_events WHERE event_id=?", (event_id,)).fetchone()
        return dict(row)


__all__ = ["EventStoreMixin"]
