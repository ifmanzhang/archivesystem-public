from __future__ import annotations

from typing import Any

from fastapi.staticfiles import StaticFiles


FRONTEND_NO_CACHE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma": "no-cache",
    "Expires": "0",
}


class NoCacheStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope: dict[str, Any]):
        response = await super().get_response(path, scope)
        for key, value in FRONTEND_NO_CACHE_HEADERS.items():
            response.headers[key] = value
        return response
