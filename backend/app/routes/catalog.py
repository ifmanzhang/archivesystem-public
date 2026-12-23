from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends

from backend.app.app_host.error_handlers import create_api_router
from ..api_domain_services import CatalogApiService
from ..api_models import EmbeddingCoverageResponse, MetadataCoverageResponse, MetadataFacetsResponse, ThumbnailCoverageResponse


def create_catalog_router(
    require_catalog_service: Callable[[], CatalogApiService],
) -> APIRouter:
    router = create_api_router()

    @router.get("/api/metadata/facets", response_model=MetadataFacetsResponse)
    def api_metadata_facets(
        root_id: str | None = None,
        folder_path: str | None = None,
        media_types: str | None = None,
        svc: CatalogApiService = Depends(require_catalog_service),
    ) -> dict[str, list[dict[str, Any]]]:
        return svc.metadata_facets(
            root_id=root_id,
            folder_path=folder_path,
            media_types=_split_media_types(media_types),
        )

    @router.get("/api/index/coverage", response_model=EmbeddingCoverageResponse)
    def api_embedding_coverage(
        verify: bool = False,
        root_id: str | None = None,
        folder_path: str | None = None,
        media_types: str | None = None,
        tag: str | None = None,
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
        svc: CatalogApiService = Depends(require_catalog_service),
    ) -> dict[str, Any]:
        return svc.embedding_coverage(
            verify=verify,
            root_id=root_id,
            folder_path=folder_path,
            media_types=_split_media_types(media_types),
            **_asset_filter_kwargs(
                tag=tag,
                camera_model_include=camera_model_include,
                camera_model_exclude=camera_model_exclude,
                lens_model_include=lens_model_include,
                lens_model_exclude=lens_model_exclude,
                file_format_include=file_format_include,
                file_format_exclude=file_format_exclude,
                shot_year_include=shot_year_include,
                shot_year_exclude=shot_year_exclude,
                shot_month_include=shot_month_include,
                shot_month_exclude=shot_month_exclude,
                shot_day_include=shot_day_include,
                shot_day_exclude=shot_day_exclude,
            ),
        )

    @router.get("/api/thumbnails/coverage", response_model=ThumbnailCoverageResponse)
    def api_thumbnail_coverage(
        root_id: str | None = None,
        folder_path: str | None = None,
        media_types: str | None = None,
        verify: bool = False,
        tag: str | None = None,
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
        svc: CatalogApiService = Depends(require_catalog_service),
    ) -> dict[str, Any]:
        return svc.thumbnail_coverage(
            root_id=root_id,
            folder_path=folder_path,
            media_types=_split_media_types(media_types),
            verify=verify,
            **_asset_filter_kwargs(
                tag=tag,
                camera_model_include=camera_model_include,
                camera_model_exclude=camera_model_exclude,
                lens_model_include=lens_model_include,
                lens_model_exclude=lens_model_exclude,
                file_format_include=file_format_include,
                file_format_exclude=file_format_exclude,
                shot_year_include=shot_year_include,
                shot_year_exclude=shot_year_exclude,
                shot_month_include=shot_month_include,
                shot_month_exclude=shot_month_exclude,
                shot_day_include=shot_day_include,
                shot_day_exclude=shot_day_exclude,
            ),
        )

    @router.get("/api/metadata/coverage", response_model=MetadataCoverageResponse)
    def api_metadata_coverage(
        root_id: str | None = None,
        folder_path: str | None = None,
        media_types: str | None = None,
        tag: str | None = None,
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
        svc: CatalogApiService = Depends(require_catalog_service),
    ) -> dict[str, Any]:
        return svc.metadata_coverage(
            root_id=root_id,
            folder_path=folder_path,
            media_types=_split_media_types(media_types),
            **_asset_filter_kwargs(
                tag=tag,
                camera_model_include=camera_model_include,
                camera_model_exclude=camera_model_exclude,
                lens_model_include=lens_model_include,
                lens_model_exclude=lens_model_exclude,
                file_format_include=file_format_include,
                file_format_exclude=file_format_exclude,
                shot_year_include=shot_year_include,
                shot_year_exclude=shot_year_exclude,
                shot_month_include=shot_month_include,
                shot_month_exclude=shot_month_exclude,
                shot_day_include=shot_day_include,
                shot_day_exclude=shot_day_exclude,
            ),
        )

    return router


def _split_media_types(value: str | None) -> list[str] | None:
    if not value:
        return None
    return [part.strip() for part in value.split(",") if part.strip()]


def _split_csv(value: str | None) -> list[str]:
    if not value:
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


def _asset_filter_kwargs(**values: str | None) -> dict[str, Any]:
    return {
        "tag": values.get("tag"),
        "camera_model_include": _split_csv(values.get("camera_model_include")),
        "camera_model_exclude": _split_csv(values.get("camera_model_exclude")),
        "lens_model_include": _split_csv(values.get("lens_model_include")),
        "lens_model_exclude": _split_csv(values.get("lens_model_exclude")),
        "file_format_include": _split_csv(values.get("file_format_include")),
        "file_format_exclude": _split_csv(values.get("file_format_exclude")),
        "shot_year_include": _split_csv(values.get("shot_year_include")),
        "shot_year_exclude": _split_csv(values.get("shot_year_exclude")),
        "shot_month_include": _split_csv(values.get("shot_month_include")),
        "shot_month_exclude": _split_csv(values.get("shot_month_exclude")),
        "shot_day_include": _split_csv(values.get("shot_day_include")),
        "shot_day_exclude": _split_csv(values.get("shot_day_exclude")),
    }
