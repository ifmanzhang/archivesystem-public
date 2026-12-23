from __future__ import annotations

from .app_host.composition import AppContainer, create_app, get_app_container
from .app_host.error_handlers import exception_to_http


# Uvicorn and the desktop launcher import this stable module-level entrypoint.
app = create_app()

# Compatibility export for extensions that imported the former mapper. Route
# composition itself uses the canonical exception policy from error_handlers.
map_errors = exception_to_http


__all__ = ["AppContainer", "app", "create_app", "get_app_container", "map_errors"]
