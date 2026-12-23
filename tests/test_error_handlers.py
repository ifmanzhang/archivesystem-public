from __future__ import annotations

import sqlite3
import unittest

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.app.app_host.error_handlers import (
    INTERNAL_ERROR_DETAIL,
    TRANSIENT_DATABASE_DETAIL,
    create_api_router,
    install_exception_handlers,
)
from backend.app.core.errors import LockedError, NotFoundError


class ErrorHandlerTest(unittest.TestCase):
    def _client(self) -> TestClient:
        app = FastAPI()
        install_exception_handlers(app)
        router = create_api_router()

        @router.get("/sync/{error_kind}")
        def sync_error(error_kind: str) -> dict[str, bool]:
            self._raise(error_kind)
            return {"ok": True}

        @router.get("/async/{error_kind}")
        async def async_error(error_kind: str) -> dict[str, bool]:
            self._raise(error_kind)
            return {"ok": True}

        @router.get("/http-exception")
        def http_exception() -> None:
            raise HTTPException(status_code=409, detail="conflict")

        app.include_router(router)
        return TestClient(app, raise_server_exceptions=False)

    @staticmethod
    def _raise(error_kind: str) -> None:
        errors: dict[str, Exception] = {
            "locked": LockedError("catalog locked"),
            "missing": NotFoundError("asset missing"),
            "bad-input": ValueError("invalid request"),
            "busy": sqlite3.OperationalError("database is locked"),
            "unexpected": RuntimeError("token=secret-internal-value"),
        }
        raise errors[error_kind]

    def test_sync_and_async_routes_share_the_public_mapping(self) -> None:
        expected = {
            "locked": (423, "catalog locked"),
            "missing": (404, "asset missing"),
            "bad-input": (400, "invalid request"),
            "busy": (503, TRANSIENT_DATABASE_DETAIL),
        }

        with self._client() as client:
            for route_kind in ("sync", "async"):
                for error_kind, (status, detail) in expected.items():
                    with self.subTest(route_kind=route_kind, error_kind=error_kind):
                        response = client.get(f"/{route_kind}/{error_kind}")
                        self.assertEqual(status, response.status_code)
                        self.assertEqual({"detail": detail}, response.json())

    def test_http_exception_passes_through_unchanged(self) -> None:
        with self._client() as client:
            response = client.get("/http-exception")

        self.assertEqual(409, response.status_code)
        self.assertEqual({"detail": "conflict"}, response.json())

    def test_unexpected_exception_does_not_leak_internal_detail(self) -> None:
        with self.assertLogs("backend.app.app_host.error_handlers", level="ERROR") as logs:
            with self._client() as client:
                response = client.get("/sync/unexpected")

        self.assertEqual(500, response.status_code)
        self.assertEqual({"detail": INTERNAL_ERROR_DETAIL}, response.json())
        self.assertNotIn("secret-internal-value", response.text)
        self.assertIn("secret-internal-value", "\n".join(logs.output))

    def test_app_handler_uses_the_same_safe_policy_outside_mapped_router(self) -> None:
        app = FastAPI()
        install_exception_handlers(app)

        @app.get("/outside")
        def outside() -> None:
            raise RuntimeError("private filesystem path")

        with self.assertLogs("backend.app.app_host.error_handlers", level="ERROR"):
            with TestClient(app, raise_server_exceptions=False) as client:
                response = client.get("/outside")

        self.assertEqual(500, response.status_code)
        self.assertEqual({"detail": INTERNAL_ERROR_DETAIL}, response.json())
        self.assertNotIn("private filesystem path", response.text)
        self.assertEqual("nosniff", response.headers["X-Content-Type-Options"])
        self.assertEqual("no-referrer", response.headers["Referrer-Policy"])
        self.assertIn("default-src 'self'", response.headers["Content-Security-Policy"])


if __name__ == "__main__":
    unittest.main()
