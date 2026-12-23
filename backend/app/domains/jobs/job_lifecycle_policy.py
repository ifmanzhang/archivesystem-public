from __future__ import annotations

from backend.app.dtos.lifecycle import JobLifecycleDecision, JobLifecycleDiagnostic
from backend.app.domains.jobs.job_lifecycle_table import JOB_LIFECYCLE_TRANSITION_TABLE, transition_allows, transition_contract_for
from backend.app.domains.jobs.runtime.status import ACTIVE_JOB_STATUSES, TERMINAL_JOB_STATUSES


def lifecycle_decision(
    *,
    job_kind: str,
    job_id: str,
    action: str,
    should_stop: bool,
    previous_status: str | None,
    next_status: str | None,
    safe_boundary: str | None = None,
    diagnostic: JobLifecycleDiagnostic | None = None,
) -> JobLifecycleDecision:
    payload = {
        "job_kind": job_kind,
        "job_id": job_id,
        "action": action,
        "should_stop": should_stop,
        "should_pause": action.endswith("_pause"),
        "previous_status": previous_status,
        "next_status": next_status,
        "safe_boundary": safe_boundary,
    }
    if diagnostic is not None:
        payload["diagnostic"] = diagnostic
    return payload
