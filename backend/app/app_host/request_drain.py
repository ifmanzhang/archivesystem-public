from __future__ import annotations

from collections.abc import Collection

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .background_tasks import BackgroundTaskRegistry, BackgroundTaskRegistryClosedError


APPLICATION_DRAINING_DETAIL = "应用正在关闭"


class RequestDrainMiddleware:
    """Drain complete ASGI requests before application resources are closed."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        registry: BackgroundTaskRegistry,
        excluded_paths: Collection[str] = (),
    ) -> None:
        self.app = app
        self.registry = registry
        self.excluded_paths = frozenset(excluded_paths)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("path") in self.excluded_paths:
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method") or "HTTP")
        path = str(scope.get("path") or "/")
        entered = False
        try:
            with self.registry.track(f"http:{method} {path}"):
                entered = True
                await self.app(scope, receive, send)
        except BackgroundTaskRegistryClosedError:
            if entered:
                raise
            response = JSONResponse(
                status_code=503,
                content={"detail": APPLICATION_DRAINING_DETAIL},
            )
            await response(scope, receive, send)


__all__ = ["APPLICATION_DRAINING_DETAIL", "RequestDrainMiddleware"]
