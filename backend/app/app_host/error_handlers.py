from __future__ import annotations

import logging
import sqlite3
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.responses import Response

from backend.app.core.errors import LockedError, NotFoundError
from backend.app.core.system_utils import is_transient_sqlite_error
from .background_tasks import BackgroundTaskRegistryClosedError
from .http_security import http_security_headers
from .request_drain import APPLICATION_DRAINING_DETAIL

LOGGER = logging.getLogger(__name__)

INTERNAL_ERROR_DETAIL = "Internal server error"
TRANSIENT_DATABASE_DETAIL = "后台数据库正忙，请稍后重试"


def exception_to_http(exc: Exception) -> HTTPException:
    """Map application exceptions to the stable public HTTP error contract."""
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, sqlite3.OperationalError) and is_transient_sqlite_error(exc):
        return HTTPException(status_code=503, detail=TRANSIENT_DATABASE_DETAIL)
    if isinstance(exc, BackgroundTaskRegistryClosedError):
        return HTTPException(status_code=503, detail=APPLICATION_DRAINING_DETAIL)
    if isinstance(exc, LockedError):
        return HTTPException(status_code=423, detail=str(exc))
    if isinstance(exc, NotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail="Resource not found")
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail=INTERNAL_ERROR_DETAIL)


def _log_unexpected_exception(request: Request, exc: Exception, mapped: HTTPException) -> None:
    if mapped.status_code < 500 or mapped.status_code == 503:
        return
    LOGGER.error(
        "Unhandled API exception for %s %s",
        request.method,
        request.url.path,
        exc_info=(type(exc), exc, exc.__traceback__),
    )


class ExceptionMappingRoute(APIRoute):
    """Apply the API error policy once for both sync and async endpoints."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        original_route_handler = super().get_route_handler()

        async def mapped_route_handler(request: Request) -> Response:
            try:
                return await original_route_handler(request)
            except HTTPException:
                raise
            except Exception as exc:
                mapped = exception_to_http(exc)
                _log_unexpected_exception(request, exc, mapped)
                raise mapped from exc

        return mapped_route_handler


def create_api_router(
    *args: Any,
    **kwargs: Any,
) -> APIRouter:
    """Create a router that uses the canonical exception mapping policy."""
    kwargs.setdefault("route_class", ExceptionMappingRoute)
    return APIRouter(*args, **kwargs)


async def _exception_response(request: Request, exc: Exception) -> JSONResponse:
    mapped = exception_to_http(exc)
    _log_unexpected_exception(request, exc, mapped)
    headers = dict(mapped.headers or {})
    headers.update(http_security_headers())
    return JSONResponse(
        status_code=mapped.status_code,
        content={"detail": jsonable_encoder(mapped.detail)},
        headers=headers,
    )


def install_exception_handlers(app: FastAPI) -> None:
    """Install the same policy for errors raised outside mapped API routes."""
    app.add_exception_handler(LockedError, _exception_response)
    app.add_exception_handler(NotFoundError, _exception_response)
    app.add_exception_handler(FileNotFoundError, _exception_response)
    app.add_exception_handler(ValueError, _exception_response)
    app.add_exception_handler(sqlite3.OperationalError, _exception_response)
    app.add_exception_handler(BackgroundTaskRegistryClosedError, _exception_response)
    app.add_exception_handler(Exception, _exception_response)


__all__ = [
    "ExceptionMappingRoute",
    "INTERNAL_ERROR_DETAIL",
    "TRANSIENT_DATABASE_DETAIL",
    "create_api_router",
    "exception_to_http",
    "install_exception_handlers",
]
