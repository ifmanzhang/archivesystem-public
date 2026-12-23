from __future__ import annotations

from typing import TypedDict


class JobLifecycleTransitionContract(TypedDict):
    request_pause: tuple[str, ...]
    request_resume: tuple[str, ...]
    request_cancel: tuple[str, ...]
    safe_boundary_pause: tuple[str, ...]
    safe_boundary_cancel: tuple[str, ...]
    terminal: tuple[str, ...]


SCAN_STYLE_TRANSITIONS: JobLifecycleTransitionContract = {
    "request_pause": ("queued", "running"),
    "request_resume": ("pausing", "paused"),
    "request_cancel": ("queued", "running", "pausing", "paused"),
    "safe_boundary_pause": ("pausing", "paused"),
    "safe_boundary_cancel": ("cancelling",),
    "terminal": ("completed", "completed_with_errors", "failed", "cancelled"),
}

COPY_STYLE_TRANSITIONS: JobLifecycleTransitionContract = {
    "request_pause": ("queued", "running"),
    "request_resume": ("pausing", "paused"),
    "request_cancel": ("queued", "running", "pausing", "paused"),
    "safe_boundary_pause": ("pausing", "paused"),
    "safe_boundary_cancel": ("cancelling",),
    "terminal": ("completed", "completed_with_errors", "failed", "cancelled"),
}

JOB_LIFECYCLE_TRANSITION_TABLE: dict[str, JobLifecycleTransitionContract] = {
    "scan": SCAN_STYLE_TRANSITIONS,
    "thumbnail": SCAN_STYLE_TRANSITIONS,
    "metadata": SCAN_STYLE_TRANSITIONS,
    "embedding": SCAN_STYLE_TRANSITIONS,
    "video": SCAN_STYLE_TRANSITIONS,
    "video_stage": SCAN_STYLE_TRANSITIONS,
    "image_cluster": SCAN_STYLE_TRANSITIONS,
    "copy": COPY_STYLE_TRANSITIONS,
    "copy_verify": COPY_STYLE_TRANSITIONS,
}


def transition_contract_for(job_kind: str) -> JobLifecycleTransitionContract:
    return JOB_LIFECYCLE_TRANSITION_TABLE[job_kind]


def transition_allows(job_kind: str, action: str, status: str | None) -> bool:
    if status is None:
        return False
    return status in transition_contract_for(job_kind)[action]
