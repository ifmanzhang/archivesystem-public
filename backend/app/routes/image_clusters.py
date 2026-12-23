from __future__ import annotations

from typing import Callable

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.app.app_host.error_handlers import create_api_router
from backend.app.api_models import (
    ImageClusterBulkActionResponse,
    ImageClusterBulkDecisionRequest,
    ImageClusterCreateRequest,
    ImageClusterDecisionRequest,
    ImageClusterDecisionResponse,
    ImageClusterExplanationResponse,
    ImageClusterGroupResponse,
    ImageClusterGroupPageResponse,
    ImageClusterRefreshRequest,
    ImageClusterRefreshResponse,
    ImageClusterRunGroupsResponse,
    ImageClusterRunResponse,
    ImageClusterSaveCollectionRequest,
    ImageClusterTagGroupRequest,
    ImageClusterJobResponse,
    ImageClusterResultResponse,
)
from backend.app.domains.assets.image_cluster_service import ImageClusterApiService, ImageClusterConflictError


def create_image_clusters_router(
    require_image_cluster_service: Callable[[], ImageClusterApiService],
    run_detached: Callable[[str, Callable[[], None]], None],
) -> APIRouter:
    router = create_api_router()

    @router.post("/api/image-clusters/jobs", response_model=ImageClusterJobResponse)
    def api_create_image_cluster_job(
        payload: ImageClusterCreateRequest,
        svc: ImageClusterApiService = Depends(require_image_cluster_service),
    ) -> dict:
        try:
            return svc.create_job(payload, run_detached)
        except ImageClusterConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc))

    @router.get("/api/image-clusters/jobs/{job_id}", response_model=ImageClusterResultResponse)
    def api_image_cluster_result(
        job_id: str,
        svc: ImageClusterApiService = Depends(require_image_cluster_service),
    ) -> dict:
        try:
            return svc.get_result(job_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @router.get("/api/image-clusters/jobs/{job_id}/clusters/{cluster_id}", response_model=ImageClusterGroupPageResponse)
    def api_image_cluster_group(
        job_id: str,
        cluster_id: str,
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=80, ge=1, le=200),
        svc: ImageClusterApiService = Depends(require_image_cluster_service),
    ) -> dict:
        try:
            return svc.get_group_page(job_id, cluster_id, page=page, page_size=page_size)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @router.get("/api/image-clusters/jobs/{job_id}/singletons", response_model=ImageClusterGroupPageResponse)
    def api_image_cluster_singletons(
        job_id: str,
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=80, ge=1, le=200),
        svc: ImageClusterApiService = Depends(require_image_cluster_service),
    ) -> dict:
        try:
            return svc.get_singletons_page(job_id, page=page, page_size=page_size)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @router.get("/api/image-clusters/runs/{run_id}", response_model=ImageClusterRunResponse)
    def api_image_cluster_run(
        run_id: str,
        svc: ImageClusterApiService = Depends(require_image_cluster_service),
    ) -> dict:
        return svc.get_run(run_id)

    @router.get("/api/image-clusters/runs/{run_id}/groups", response_model=ImageClusterRunGroupsResponse)
    def api_image_cluster_run_groups(
        run_id: str,
        status: str | None = None,
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=50, ge=1, le=200),
        svc: ImageClusterApiService = Depends(require_image_cluster_service),
    ) -> dict:
        return svc.list_run_groups(run_id, status=status, page=page, page_size=page_size)

    @router.get("/api/image-clusters/runs/{run_id}/groups/{group_id}", response_model=ImageClusterGroupResponse)
    def api_image_cluster_run_group(
        run_id: str,
        group_id: str,
        svc: ImageClusterApiService = Depends(require_image_cluster_service),
    ) -> dict:
        return svc.get_run_group(run_id, group_id)

    @router.get("/api/image-clusters/runs/{run_id}/groups/{group_id}/explanation", response_model=ImageClusterExplanationResponse)
    def api_image_cluster_group_explanation(
        run_id: str,
        group_id: str,
        svc: ImageClusterApiService = Depends(require_image_cluster_service),
    ) -> dict:
        return svc.get_group_explanation(run_id, group_id)

    @router.post(
        "/api/image-clusters/runs/{run_id}/groups/{group_id}/decisions",
        response_model=ImageClusterDecisionResponse,
    )
    def api_image_cluster_group_decision(
        run_id: str,
        group_id: str,
        payload: ImageClusterDecisionRequest,
        svc: ImageClusterApiService = Depends(require_image_cluster_service),
    ) -> dict:
        return svc.set_group_decision(run_id, group_id, payload.decision, payload.payload)

    @router.post(
        "/api/image-clusters/runs/{run_id}/groups/{group_id}/save-collection",
        response_model=ImageClusterBulkActionResponse,
    )
    def api_image_cluster_save_group_collection(
        run_id: str,
        group_id: str,
        payload: ImageClusterSaveCollectionRequest,
        svc: ImageClusterApiService = Depends(require_image_cluster_service),
    ) -> dict:
        return svc.save_group_collection(
            run_id,
            group_id,
            mode=payload.mode,
            collection_name=payload.collection_name,
            collection_id=payload.collection_id,
            asset_ids=payload.asset_ids,
        )

    @router.post(
        "/api/image-clusters/runs/{run_id}/groups/{group_id}/tags",
        response_model=ImageClusterBulkActionResponse,
    )
    def api_image_cluster_tag_group(
        run_id: str,
        group_id: str,
        payload: ImageClusterTagGroupRequest,
        svc: ImageClusterApiService = Depends(require_image_cluster_service),
    ) -> dict:
        return svc.tag_group(run_id, group_id, mode=payload.mode, tags=payload.tags, asset_ids=payload.asset_ids)

    @router.post("/api/image-clusters/runs/{run_id}/groups/bulk-decisions", response_model=ImageClusterBulkActionResponse)
    def api_image_cluster_bulk_decisions(
        run_id: str,
        payload: ImageClusterBulkDecisionRequest,
        svc: ImageClusterApiService = Depends(require_image_cluster_service),
    ) -> dict:
        return svc.bulk_group_decisions(run_id, payload.group_ids, payload.decision, payload.payload)

    @router.post("/api/image-clusters/runs/{run_id}/refresh", response_model=ImageClusterRefreshResponse)
    def api_image_cluster_refresh_run(
        run_id: str,
        payload: ImageClusterRefreshRequest | None = None,
        svc: ImageClusterApiService = Depends(require_image_cluster_service),
    ) -> dict:
        return svc.refresh_run(run_id, mode=(payload.mode if payload else "incremental"))

    return router
