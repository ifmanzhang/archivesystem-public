from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends, Response
from fastapi.responses import FileResponse

from backend.app.app_host.error_handlers import create_api_router
from backend.app.app_host.openapi_responses import binary_response_docs
from backend.app.domains.assets.asset_listing_query import AssetFilterQuery, AssetListQuery
from ..api_models import (
    AdjustmentApplyToRequest,
    AdjustmentRenderRequest,
    AssetAdjustmentResponse,
    AdjustmentBatchResponse,
    AssetPageResponse,
    AssetResponse,
    BulkCollectionItemsRequest,
    BulkCollectionItemsResponse,
    BulkTagsRequest,
    BulkTagsResponse,
    CollectionItemRequest,
    CollectionItemResponse,
    CollectionRequest,
    CollectionResponse,
    CollectionWithItemsRequest,
    CollectionWithItemsResponse,
    FullPreviewRequest,
    FullPreviewResponse,
    ImageAdjustmentsRequest,
    TagsRequest,
    TagResponse,
)
from ..api_domain_services import AssetApiService


def create_assets_router(
    require_asset_service: Callable[[], AssetApiService],
) -> APIRouter:
    router = create_api_router()

    @router.get("/api/assets", response_model=AssetPageResponse)
    def api_assets(
        query: str | None = None,
        media_type: str | None = None,
        media_types: str | None = None,
        tag: str | None = None,
        camera_make: str | None = None,
        camera_model: str | None = None,
        lens_model: str | None = None,
        shot_from: str | None = None,
        shot_to: str | None = None,
        file_format: str | None = None,
        camera_model_include: str | None = None,
        camera_model_exclude: str | None = None,
        lens_model_include: str | None = None,
        lens_model_exclude: str | None = None,
        file_format_include: str | None = None,
        file_format_exclude: str | None = None,
        shot_year_include: str | None = None,
        shot_year_exclude: str | None = None,
        shot_month_include: str | None = None,
        shot_month_exclude: str | None = None,
        shot_day_include: str | None = None,
        shot_day_exclude: str | None = None,
        is_raw: bool | None = None,
        scan_status: str | None = None,
        root_id: str | None = None,
        folder_path: str | None = None,
        saved_view_id: str | None = None,
        quick_view_id: str | None = None,
        sort_by: str = "updated_at",
        sort_dir: str = "desc",
        page: int = 1,
        page_size: int = 60,
        cursor: str | None = None,
        svc: AssetApiService = Depends(require_asset_service),
    ) -> dict[str, Any]:
        listing_query = AssetListQuery(
            filters=AssetFilterQuery(
                query=query,
                media_type=media_type,
                media_types=_split_media_types(media_types),
                tag=tag,
                camera_make=camera_make,
                camera_model=camera_model,
                lens_model=lens_model,
                shot_from=shot_from,
                shot_to=shot_to,
                file_format=file_format,
                camera_model_include=_split_csv(camera_model_include),
                camera_model_exclude=_split_csv(camera_model_exclude),
                lens_model_include=_split_csv(lens_model_include),
                lens_model_exclude=_split_csv(lens_model_exclude),
                file_format_include=_split_csv(file_format_include),
                file_format_exclude=_split_csv(file_format_exclude),
                shot_year_include=_split_csv(shot_year_include),
                shot_year_exclude=_split_csv(shot_year_exclude),
                shot_month_include=_split_csv(shot_month_include),
                shot_month_exclude=_split_csv(shot_month_exclude),
                shot_day_include=_split_csv(shot_day_include),
                shot_day_exclude=_split_csv(shot_day_exclude),
                is_raw=is_raw,
                scan_status=scan_status,
                root_id=root_id,
                folder_path=folder_path,
            ),
            saved_view_id=saved_view_id,
            quick_view_id=quick_view_id,
            sort_by=sort_by,
            sort_dir=sort_dir,
            page=page,
            page_size=page_size,
            cursor=cursor,
        )
        return svc.list_assets(listing_query)

    @router.get("/api/assets/{asset_id}", response_model=AssetResponse)
    def api_asset(asset_id: str, svc: AssetApiService = Depends(require_asset_service)) -> dict[str, Any]:
        return svc.get_asset(asset_id)

    @router.get(
        "/api/assets/{asset_id}/thumbnail",
        response_class=Response,
        responses=binary_response_docs("image/jpeg", include_no_content=True),
    )
    def api_thumbnail(asset_id: str, svc: AssetApiService = Depends(require_asset_service)):
        data = svc.read_thumbnail(asset_id)
        headers = {"Cache-Control": "no-store, max-age=0"}
        if data is None:
            return Response(status_code=204, headers=headers)
        return Response(content=data, media_type="image/jpeg", headers=headers)

    @router.get(
        "/api/assets/{asset_id}/preview",
        response_class=Response,
        responses=binary_response_docs("image/*", include_no_content=True),
    )
    def api_preview(asset_id: str, svc: AssetApiService = Depends(require_asset_service)):
        preview = svc.preview_file(asset_id)
        if preview is not None:
            file_path, media_type = preview
            return FileResponse(file_path, media_type=media_type)

        data = svc.read_thumbnail(asset_id)
        headers = {"Cache-Control": "no-store, max-age=0"}
        if data is None:
            return Response(status_code=204, headers=headers)
        return Response(content=data, media_type="image/jpeg", headers=headers)

    @router.get(
        "/api/assets/{asset_id}/adjusted-preview",
        response_class=Response,
        responses=binary_response_docs("image/jpeg", include_no_content=True),
    )
    def api_adjusted_preview_file(asset_id: str, svc: AssetApiService = Depends(require_asset_service)):
        preview = svc.adjusted_preview_file(asset_id)
        if preview is None:
            return Response(status_code=204, headers={"Cache-Control": "no-store, max-age=0"})
        file_path, media_type = preview
        return FileResponse(file_path, media_type=media_type, headers={"Cache-Control": "no-store, max-age=0"})

    @router.post("/api/assets/{asset_id}/full-preview", response_model=FullPreviewResponse)
    def api_full_preview(
        asset_id: str,
        payload: FullPreviewRequest | None = None,
        svc: AssetApiService = Depends(require_asset_service),
    ) -> dict[str, Any]:
        return svc.ensure_full_preview(asset_id, mode=(payload.mode if payload else "best"))

    @router.get("/api/assets/{asset_id}/adjustments", response_model=AssetAdjustmentResponse)
    def api_get_adjustments(asset_id: str, svc: AssetApiService = Depends(require_asset_service)) -> dict[str, Any]:
        return svc.get_adjustments(asset_id)

    @router.put("/api/assets/{asset_id}/adjustments", response_model=AssetAdjustmentResponse)
    def api_save_adjustments(
        asset_id: str,
        payload: ImageAdjustmentsRequest,
        svc: AssetApiService = Depends(require_asset_service),
    ) -> dict[str, Any]:
        return svc.save_adjustments(asset_id, payload.dict())

    @router.delete("/api/assets/{asset_id}/adjustments", response_model=AssetAdjustmentResponse)
    def api_reset_adjustments(asset_id: str, svc: AssetApiService = Depends(require_asset_service)) -> dict[str, Any]:
        return svc.reset_adjustments(asset_id)

    @router.post("/api/assets/{asset_id}/adjusted-preview", response_model=FullPreviewResponse)
    def api_render_adjusted_preview(
        asset_id: str,
        payload: AdjustmentRenderRequest | None = None,
        svc: AssetApiService = Depends(require_asset_service),
    ) -> dict[str, Any]:
        adjustments = payload.adjustments.dict() if payload and payload.adjustments else None
        if adjustments is not None and (payload is None or payload.save):
            svc.save_adjustments(asset_id, adjustments)
        return svc.render_adjusted_preview(asset_id, adjustments)

    @router.post("/api/assets/{asset_id}/adjustments/apply-to", response_model=AdjustmentBatchResponse)
    def api_copy_adjustments_to_assets(
        asset_id: str,
        payload: AdjustmentApplyToRequest,
        svc: AssetApiService = Depends(require_asset_service),
    ) -> dict[str, Any]:
        return svc.copy_adjustments(asset_id, payload.target_asset_ids)

    @router.post("/api/assets/{asset_id}/tags", response_model=AssetResponse)
    def api_set_tags(asset_id: str, payload: TagsRequest, svc: AssetApiService = Depends(require_asset_service)) -> dict[str, Any]:
        return svc.set_tags(asset_id, payload.tags)

    @router.post("/api/assets/tags/bulk", response_model=BulkTagsResponse)
    def api_bulk_tags(payload: BulkTagsRequest, svc: AssetApiService = Depends(require_asset_service)) -> dict[str, Any]:
        return svc.bulk_update_tags(payload.asset_ids, payload.tags, mode=payload.mode)

    @router.get("/api/tags", response_model=list[TagResponse])
    def api_tags(svc: AssetApiService = Depends(require_asset_service)) -> list[dict[str, Any]]:
        return svc.list_tags()

    @router.get("/api/collections", response_model=list[CollectionResponse])
    def api_collections(svc: AssetApiService = Depends(require_asset_service)) -> list[dict[str, Any]]:
        return svc.list_collections()

    @router.post("/api/collections", response_model=CollectionResponse)
    def api_create_collection(payload: CollectionRequest, svc: AssetApiService = Depends(require_asset_service)) -> dict[str, Any]:
        return svc.create_collection(payload.name)

    @router.post("/api/collections/{collection_id}/items", response_model=CollectionItemResponse)
    def api_add_collection_item(
        collection_id: str,
        payload: CollectionItemRequest,
        svc: AssetApiService = Depends(require_asset_service),
    ) -> dict[str, Any]:
        return svc.add_to_collection(collection_id, payload.asset_id)

    @router.post("/api/collections/{collection_id}/items/bulk", response_model=BulkCollectionItemsResponse)
    def api_add_collection_items_bulk(
        collection_id: str,
        payload: BulkCollectionItemsRequest,
        svc: AssetApiService = Depends(require_asset_service),
    ) -> dict[str, Any]:
        return svc.bulk_add_to_collection(collection_id, payload.asset_ids)

    @router.post("/api/collections/with-items", response_model=CollectionWithItemsResponse)
    def api_create_collection_with_items(
        payload: CollectionWithItemsRequest,
        svc: AssetApiService = Depends(require_asset_service),
    ) -> dict[str, Any]:
        return svc.create_collection_with_items(payload.name, payload.asset_ids)

    return router


def _split_media_types(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def _split_csv(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]
