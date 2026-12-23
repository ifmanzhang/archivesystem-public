from __future__ import annotations

from pydantic import Field

from ._base import IgnoreExtraRequestModel, ResponseContractModel


class CurvePointRequest(IgnoreExtraRequestModel):
    x: int
    y: int


class CurveSetRequest(IgnoreExtraRequestModel):
    luma: list[CurvePointRequest] | None = None
    r: list[CurvePointRequest] | None = None
    g: list[CurvePointRequest] | None = None
    b: list[CurvePointRequest] | None = None


class ImageAdjustmentsRequest(IgnoreExtraRequestModel):
    temperature_kelvin: float | None = None
    temperature: float | None = None
    tint: float = 0
    exposure_ev: float | None = None
    exposure: float | None = None
    contrast: float = 0
    saturation: float = 0
    curves: CurveSetRequest | None = None


class AdjustmentCurvePointResponse(ResponseContractModel):
    x: int
    y: int


class AdjustmentCurvesResponse(ResponseContractModel):
    luma: list[AdjustmentCurvePointResponse]
    r: list[AdjustmentCurvePointResponse]
    g: list[AdjustmentCurvePointResponse]
    b: list[AdjustmentCurvePointResponse]


class ImageAdjustmentsResponse(ResponseContractModel):
    temperature_kelvin: float
    tint: float
    exposure_ev: float
    contrast: float
    saturation: float
    curves: AdjustmentCurvesResponse


class AdjustmentBaselineResponse(ResponseContractModel):
    temperature_kelvin: float
    tint: float
    source: str
    working_domain: str


class AssetAdjustmentResponse(ResponseContractModel):
    asset_id: str
    adjustments: ImageAdjustmentsResponse
    baseline: AdjustmentBaselineResponse
    working_domain: str
    version: int
    updated_at: str | None
    is_default: bool


class AdjustmentPresetResponse(ResponseContractModel):
    preset_id: str
    name: str
    adjustments: ImageAdjustmentsResponse
    version: int
    created_at: str
    updated_at: str


class AdjustmentBatchItemResponse(ResponseContractModel):
    asset_id: str
    status: str
    reason: str | None = None


class AdjustmentBatchResponse(ResponseContractModel):
    source_asset_id: str | None = None
    source_version: int | None = None
    preset_id: str | None = None
    preset_name: str | None = None
    copied: int | None = None
    applied: int | None = None
    skipped: int
    results: list[AdjustmentBatchItemResponse]


class AdjustmentPresetDeleteResponse(ResponseContractModel):
    preset_id: str
    deleted: bool
    name: str


class AdjustmentPresetCreateRequest(IgnoreExtraRequestModel):
    name: str = Field(min_length=1, max_length=120)
    adjustments: ImageAdjustmentsRequest


class AdjustmentPresetUpdateRequest(IgnoreExtraRequestModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    adjustments: ImageAdjustmentsRequest | None = None


class AdjustmentCopyRequest(IgnoreExtraRequestModel):
    source_asset_id: str = Field(min_length=1)
    target_asset_ids: list[str] = Field(default_factory=list)


class AdjustmentPresetApplyRequest(IgnoreExtraRequestModel):
    target_asset_ids: list[str] = Field(default_factory=list)


class AdjustmentRenderRequest(IgnoreExtraRequestModel):
    adjustments: ImageAdjustmentsRequest | None = None
    save: bool = True


class AdjustmentApplyToRequest(IgnoreExtraRequestModel):
    target_asset_ids: list[str] = Field(default_factory=list)
