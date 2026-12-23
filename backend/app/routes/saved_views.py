from __future__ import annotations

from contextlib import nullcontext
import threading
from typing import Any, Callable

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from backend.app.app_host.error_handlers import create_api_router
from backend.app.api_models import (
    QuickViewResponse,
    SavedViewCreateRequest,
    SavedViewResponse,
    SavedViewsListResponse,
    SavedViewUpdateRequest,
)
from backend.app.domains.assets.saved_views import (
    create_saved_view,
    delete_saved_view,
    get_saved_view,
    list_builtin_quick_views,
    list_saved_views,
    update_saved_view,
)


def create_saved_views_router(
    require_conn: Callable[[], Any],
    lock: threading.RLock | None = None,
) -> APIRouter:
    router = create_api_router()

    @router.get("/api/saved-views", response_model=SavedViewsListResponse)
    def api_saved_views(kind: str | None = None, conn=Depends(require_conn)) -> dict[str, Any]:
        return {"items": list_saved_views(conn, kind=kind), "quick_views": list_builtin_quick_views()}

    @router.get("/api/quick-views", response_model=list[QuickViewResponse])
    def api_quick_views() -> list[dict[str, Any]]:
        return list_saved_views_as_dicts(list_builtin_quick_views())

    @router.get("/api/saved-views/builtin", response_model=list[QuickViewResponse])
    def api_builtin_saved_views() -> list[dict[str, Any]]:
        return list_saved_views_as_dicts(list_builtin_quick_views())

    @router.post("/api/saved-views", response_model=SavedViewResponse, status_code=201)
    def api_create_saved_view(payload: SavedViewCreateRequest, conn=Depends(require_conn)) -> dict[str, Any]:
        with _write_context(lock):
            item = create_saved_view(conn, **_payload_dict(payload))
            conn.commit()
            return item

    @router.get("/api/saved-views/{saved_view_id}", response_model=SavedViewResponse)
    def api_get_saved_view(saved_view_id: str, conn=Depends(require_conn)) -> dict[str, Any]:
        return get_saved_view(conn, saved_view_id)

    @router.patch("/api/saved-views/{saved_view_id}", response_model=SavedViewResponse)
    def api_update_saved_view(saved_view_id: str, payload: SavedViewUpdateRequest, conn=Depends(require_conn)) -> dict[str, Any]:
        with _write_context(lock):
            item = update_saved_view(conn, saved_view_id, **_payload_dict(payload, exclude_unset=True))
            conn.commit()
            return item

    @router.delete("/api/saved-views/{saved_view_id}", status_code=204)
    def api_delete_saved_view(saved_view_id: str, conn=Depends(require_conn)) -> Response:
        with _write_context(lock):
            delete_saved_view(conn, saved_view_id)
            conn.commit()
            return Response(status_code=204)

    return router


def list_saved_views_as_dicts(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [dict(item) for item in items]


def _write_context(lock: threading.RLock | None):
    return lock if lock is not None else nullcontext()


def _payload_dict(payload: BaseModel, *, exclude_unset: bool = False) -> dict[str, Any]:
    model_dump = getattr(payload, "model_dump", None)
    if callable(model_dump):
        return model_dump(exclude_unset=exclude_unset)
    return payload.dict(exclude_unset=exclude_unset)
