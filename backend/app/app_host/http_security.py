from __future__ import annotations

from collections.abc import MutableMapping


APP_CSP = (
    "default-src 'self'; "
    "img-src 'self' data: blob: http://127.0.0.1:8000 http://127.0.0.1:8001; "
    "media-src 'self' blob: http://127.0.0.1:8000 http://127.0.0.1:8001; "
    "connect-src 'self' http://127.0.0.1:8000 http://127.0.0.1:8001; "
    "style-src 'self' 'unsafe-inline'; "
    "script-src 'self'"
)

HTTP_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": APP_CSP,
}


def apply_http_security_headers(headers: MutableMapping[str, str]) -> None:
    for name, value in HTTP_SECURITY_HEADERS.items():
        headers[name] = value


def http_security_headers() -> dict[str, str]:
    return dict(HTTP_SECURITY_HEADERS)


__all__ = [
    "APP_CSP",
    "HTTP_SECURITY_HEADERS",
    "apply_http_security_headers",
    "http_security_headers",
]
