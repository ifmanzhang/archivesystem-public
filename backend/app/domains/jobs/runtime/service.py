from __future__ import annotations

import sqlite3

from backend.app.domains.jobs.runtime.event_store import EventStoreMixin
from backend.app.domains.jobs.runtime.item_state import ItemStateMixin
from backend.app.domains.jobs.runtime.item_store import ItemStoreMixin
from backend.app.domains.jobs.runtime.job_store import JobStoreMixin
from backend.app.domains.jobs.runtime.lifecycle import LifecycleMixin
from backend.app.domains.jobs.runtime.recovery import RecoveryMixin
from backend.app.domains.jobs.runtime.retention import RetentionMixin
from backend.app.domains.jobs.runtime.retry_service import RetryServiceMixin
from backend.app.domains.jobs.runtime.status import (
    ACTIVE_ITEM_STATUSES,
    ACTIVE_JOB_STATUSES,
    TERMINAL_ITEM_STATUSES,
    TERMINAL_JOB_STATUSES,
)


class JobRuntimeService(
    RetryServiceMixin,
    RecoveryMixin,
    RetentionMixin,
    LifecycleMixin,
    EventStoreMixin,
    ItemStateMixin,
    ItemStoreMixin,
    JobStoreMixin,
):
    """Canonical facade for job lifecycle, items, events, recovery, and retries."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn


__all__ = [
    "ACTIVE_ITEM_STATUSES",
    "ACTIVE_JOB_STATUSES",
    "JobRuntimeService",
    "TERMINAL_ITEM_STATUSES",
    "TERMINAL_JOB_STATUSES",
]
