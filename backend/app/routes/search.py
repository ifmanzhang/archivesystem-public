from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends

from backend.app.app_host.error_handlers import create_api_router
from backend.app.api_models import AssetResponse, SearchSimilarRequest, SearchTextRequest
from ..api_domain_services import SearchApiService


def create_search_router(
    require_search_service: Callable[[], SearchApiService],
) -> APIRouter:
    router = create_api_router()

    @router.post("/api/search/text", response_model=list[AssetResponse])
    def api_search_text(payload: SearchTextRequest, svc: SearchApiService = Depends(require_search_service)) -> list[dict[str, Any]]:
        return svc.search_text(
            payload.query,
            payload.limit,
            payload.min_score,
            payload.media_types,
            root_id=payload.root_id,
            folder_path=payload.folder_path,
        )

    @router.post("/api/search/similar", response_model=list[AssetResponse])
    def api_search_similar(
        payload: SearchSimilarRequest,
        svc: SearchApiService = Depends(require_search_service),
    ) -> list[dict[str, Any]]:
        return svc.search_similar(
            payload.asset_id,
            payload.limit,
            payload.min_score,
            payload.media_types,
            root_id=payload.root_id,
            folder_path=payload.folder_path,
        )

    return router
