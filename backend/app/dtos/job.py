from __future__ import annotations

from typing import NotRequired, TypedDict

from .lifecycle import JobLifecycleDecision, JobLifecycleDiagnostic, JobLifecycleEvent


class JobRow(TypedDict, total=False):
    job_id: str
    root_id: str
    job_type: str
    status: str
    scan_phase: str
    total_files: int
    processed_files: int
    error_message: NotRequired[str | None]


class JobItemPayload(TypedDict, total=False):
    asset_id: str | None
    relative_path: str | None
    status: str
    total_units: int
    processed_units: int
    diagnostic: JobLifecycleDiagnostic


class JobProgressPayload(TypedDict, total=False):
    stage: str
    phase: str
    processed_files: int
    total_files: int
    current_asset_id: str
    current_relative_path: str
    message: str


class JobRunResult(TypedDict, total=False):
    root_id: str
    job_id: str | None
    status: str
    total_files: int
    processed_files: int
    updated_assets: int
    failed_files: int
    skipped_files: int
    error_message: str | None


class JobLifecyclePayload(JobLifecycleEvent, total=False):
    decision: JobLifecycleDecision
