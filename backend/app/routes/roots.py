from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends

from backend.app.app_host.error_handlers import create_api_router
from backend.app.api_models import (
    DirectoryPickRequest,
    DirectoryListingResponse,
    DirectoryPickResponse,
    LibraryRootResponse,
    LibraryRootTreeResponse,
    LocateRootResponse,
    RelinkCandidateResponse,
    RelinkHashRequest,
    RelinkHashScanResponse,
    RelinkScanRequest,
    RelinkScanResponse,
    RootLocateRequest,
    RootRemovalResponse,
    RootRequest,
)
from backend.app.domains.roots.root_service import RootService
from ..service import ArchiveService


def create_roots_router(
    require_unlocked: Callable[[], ArchiveService],
    require_root_service: Callable[[], RootService] | None = None,
) -> APIRouter:
    router = create_api_router()
    root_dependency = require_root_service or require_unlocked

    @router.get("/api/roots", response_model=list[LibraryRootResponse])
    def api_roots(svc: RootService = Depends(root_dependency)) -> list[dict[str, Any]]:
        return svc.list_roots()

    @router.get("/api/roots/tree", response_model=list[LibraryRootTreeResponse])
    def api_roots_tree(
        media_types: str | None = None,
        svc: RootService = Depends(root_dependency),
    ) -> list[dict[str, Any]]:
        return svc.list_root_tree(media_types=_split_media_types(media_types))

    @router.post("/api/roots", response_model=LibraryRootResponse)
    def api_add_root(payload: RootRequest, svc: RootService = Depends(root_dependency)) -> dict[str, Any]:
        return svc.add_root(payload.path)

    @router.delete("/api/roots/{root_id}", response_model=RootRemovalResponse)
    def api_remove_root(
        root_id: str,
        purge_generated: bool = False,
        svc: RootService = Depends(root_dependency),
    ) -> dict[str, Any]:
        return svc.remove_root(root_id, purge_generated)

    @router.post("/api/roots/{root_id}/locate", response_model=LocateRootResponse)
    def api_locate_root(
        root_id: str,
        payload: RootLocateRequest,
        svc: ArchiveService = Depends(require_unlocked),
    ) -> dict[str, Any]:
        return svc.locate_root(root_id, payload.path, payload.auto_update_children)

    @router.post("/api/relink/scan", response_model=RelinkScanResponse)
    def api_relink_scan(payload: RelinkScanRequest, svc: ArchiveService = Depends(require_unlocked)) -> dict[str, Any]:
        return svc.create_filename_relink_candidates(
            root_id=payload.root_id,
            search_path=payload.search_path,
            folder_path=payload.folder_path,
        )

    @router.post("/api/relink/hash-scan", response_model=RelinkHashScanResponse)
    def api_relink_hash_scan(payload: RelinkHashRequest, svc: ArchiveService = Depends(require_unlocked)) -> dict[str, Any]:
        return svc.create_hash_relink_candidates(
            root_id=payload.root_id,
            search_path=payload.search_path,
            folder_path=payload.folder_path,
            algorithm=payload.algorithm,
        )

    @router.get("/api/relink/candidates", response_model=list[RelinkCandidateResponse])
    def api_relink_candidates(
        root_id: str | None = None,
        status: str = "pending",
        svc: ArchiveService = Depends(require_unlocked),
    ) -> list[dict[str, Any]]:
        return svc.list_relink_candidates(root_id=root_id, status=status)

    @router.post("/api/relink/candidates/{candidate_id}/accept", response_model=RelinkCandidateResponse)
    def api_accept_relink_candidate(candidate_id: str, svc: ArchiveService = Depends(require_unlocked)) -> dict[str, Any]:
        return svc.accept_relink_candidate(candidate_id)

    @router.post("/api/relink/candidates/{candidate_id}/reject", response_model=RelinkCandidateResponse)
    def api_reject_relink_candidate(candidate_id: str, svc: ArchiveService = Depends(require_unlocked)) -> dict[str, Any]:
        return svc.reject_relink_candidate(candidate_id)

    @router.get("/api/filesystem/directories", response_model=DirectoryListingResponse)
    def api_directories(path: str | None = None, svc: RootService = Depends(root_dependency)) -> dict[str, Any]:
        return svc.list_directories(path)

    @router.post("/api/filesystem/pick-directory", response_model=DirectoryPickResponse)
    def api_pick_directory(payload: DirectoryPickRequest, svc: RootService = Depends(root_dependency)) -> dict[str, Any]:
        return svc.pick_directory(payload.initial_path)

    return router


def _split_media_types(value: str | None) -> list[str] | None:
    if not value:
        return None
    return [part.strip() for part in value.split(",") if part.strip()]
