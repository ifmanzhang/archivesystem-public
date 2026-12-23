from __future__ import annotations

from typing import Any, NotRequired, Literal, TypedDict


DiagnosticStatus = Literal["ok", "warning", "error", "unknown"]


class DiagnosticCheckDto(TypedDict, total=False):
    id: str
    category: str
    label: str
    status: DiagnosticStatus
    summary: str
    details: dict[str, Any]
    evidence: list[str]


class DiagnosticActionDto(TypedDict, total=False):
    action_id: str
    label: str
    destructive: bool
    summary: str
    enabled: bool


class DiagnosticReportDto(TypedDict, total=False):
    generated_at: str
    overall_status: DiagnosticStatus
    checks: list[DiagnosticCheckDto]
    actions: list[DiagnosticActionDto]
    report_path: NotRequired[str | None]


class DiagnosticActionPlanDto(TypedDict, total=False):
    plan_id: str
    plan_hash: str
    action_id: str
    destructive: bool
    summary: str
    matched_items: int
    matched_bytes: int
    expires_at: str
    matched_types: NotRequired[list[dict[str, Any]]]
    matched_groups: NotRequired[list[dict[str, Any]]]
    sample_paths: NotRequired[list[str]]
    safety_notes: NotRequired[list[str]]
    will_delete_original_media: NotRequired[bool]
    status: NotRequired[str]
    result: NotRequired[dict[str, Any]]
    error_message: NotRequired[str | None]


class DiagnosticReportSaveDto(TypedDict, total=False):
    report_name: str
    report_path: str
    created_at: str
