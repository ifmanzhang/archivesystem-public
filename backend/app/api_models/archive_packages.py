from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from ._base import IgnoreExtraRequestModel, ResponseContractModel


class ArchivePackageExecuteRequest(IgnoreExtraRequestModel):
    plan_id: str = Field(min_length=1)
    plan_hash: str = Field(min_length=1)


class ArchivePackageRestorePreflightRequest(IgnoreExtraRequestModel):
    package_path: str = Field(min_length=1)


class ArchivePackageContentResponse(ResponseContractModel):
    category: str
    label: str
    files: int
    bytes: int
    points: int | None = None


class SevenZipStatusResponse(ResponseContractModel):
    available: bool
    path: str | None = None
    source: str
    version: str | None = None
    error: str | None = None


class ArchivePackagePlanResponse(ResponseContractModel):
    plan_id: str
    plan_hash: str
    status: str
    package_name: str
    package_path: str
    report_path: str | None = None
    created_at: str
    expires_at: str
    encrypted: bool
    encryption_mode: str
    compression: str
    estimated_bytes: int
    contents: list[ArchivePackageContentResponse]
    readiness: dict[str, Any]
    sevenzip: SevenZipStatusResponse
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    can_execute: bool
    error_message: str | None = None


class ArchivePackageRestorePreflightResponse(ResponseContractModel):
    status: Literal["ok", "warning", "error", "unknown"]
    package_path: str
    readable: bool
    encrypted: bool
    encryption_mode: str
    compatible: bool
    summary: dict[str, Any]
    manifest: dict[str, Any] | None = None
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    sevenzip: SevenZipStatusResponse
