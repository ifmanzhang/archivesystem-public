from __future__ import annotations

from typing import NotRequired, TypedDict


class JobLifecycleDiagnostic(TypedDict, total=False):
    phase: str
    stage: str
    reason: str
    error: str
    safe_boundary: str
    action: str


class JobLifecycleEvent(TypedDict, total=False):
    event_id: str
    job_kind: str
    job_id: str
    action: str
    previous_status: str | None
    next_status: str | None
    safe_boundary: str | None
    diagnostic: NotRequired[JobLifecycleDiagnostic | None]
    created_at: str


class JobLifecycleDecision(TypedDict, total=False):
    job_kind: str
    job_id: str
    action: str
    should_stop: bool
    should_pause: bool
    previous_status: str | None
    next_status: str | None
    safe_boundary: str | None
    diagnostic: NotRequired[JobLifecycleDiagnostic | None]
