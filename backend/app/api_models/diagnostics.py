from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from ._base import IgnoreExtraRequestModel, ResponseContractModel


class DiagnosticActionPlanRequest(IgnoreExtraRequestModel):
    root_id: str | None = None
    folder_path: str | None = None
    types: list[str] | None = None
    vacuum: bool = False


class DiagnosticActionExecuteRequest(IgnoreExtraRequestModel):
    plan_id: str = Field(min_length=1)
    plan_hash: str = Field(min_length=1)
    selected_item_ids: list[str] | None = None


class DiagnosticReportSaveRequest(IgnoreExtraRequestModel):
    report: dict[str, Any] | None = None
    desktop_status: dict[str, Any] | None = None


class DiagnosticCheckResponse(ResponseContractModel):
    id: str
    category: str
    label: str
    status: Literal["ok", "warning", "error", "unknown"]
    summary: str
    details: dict[str, Any]
    evidence: list[str]


class DiagnosticActionResponse(ResponseContractModel):
    action_id: str
    label: str
    destructive: bool
    summary: str
    enabled: bool = True


class DiagnosticReportResponse(ResponseContractModel):
    generated_at: str
    overall_status: Literal["ok", "warning", "error", "unknown"]
    checks: list[DiagnosticCheckResponse]
    actions: list[DiagnosticActionResponse]
    report_path: str | None = None


class DiagnosticActionPlanResponse(ResponseContractModel):
    plan_id: str
    plan_hash: str
    action_id: str
    destructive: bool
    summary: str
    matched_items: int
    matched_bytes: int
    expires_at: str
    status: str
    result: dict[str, Any] | None = None
    error_message: str | None = None
    matched_types: list[dict[str, Any]] | None = None
    matched_groups: list[dict[str, Any]] | None = None
    sample_paths: list[str] | None = None
    safety_notes: list[str] | None = None
    will_delete_original_media: bool | None = None


class DiagnosticReportSaveResponse(ResponseContractModel):
    report_name: str
    report_path: str
    created_at: str
