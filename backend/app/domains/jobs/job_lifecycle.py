from __future__ import annotations

from backend.app.dtos.lifecycle import JobLifecycleDecision, JobLifecycleEvent
from backend.app.domains.jobs.job_lifecycle_policy import ACTIVE_JOB_STATUSES, TERMINAL_JOB_STATUSES
from backend.app.domains.jobs.job_lifecycle_table import JOB_LIFECYCLE_TRANSITION_TABLE, transition_allows, transition_contract_for

__all__ = [
    "ACTIVE_JOB_STATUSES",
    "TERMINAL_JOB_STATUSES",
    "JOB_LIFECYCLE_TRANSITION_TABLE",
    "JobLifecycleDecision",
    "JobLifecycleEvent",
    "transition_allows",
    "transition_contract_for",
]
