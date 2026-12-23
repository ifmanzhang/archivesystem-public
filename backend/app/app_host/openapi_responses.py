from __future__ import annotations

from typing import Any


_BINARY_SCHEMA = {"type": "string", "format": "binary"}
_EVENT_STREAM_SCHEMA = {"type": "string"}


def binary_response_docs(
    *media_types: str,
    include_partial: bool = False,
    include_no_content: bool = False,
) -> dict[int, dict[str, Any]]:
    """Describe a file response without FastAPI's default JSON placeholder."""

    content = {media_type: {"schema": dict(_BINARY_SCHEMA)} for media_type in media_types}
    responses: dict[int, dict[str, Any]] = {
        200: {"description": "Binary file", "content": content},
    }
    if include_partial:
        responses[206] = {
            "description": "Partial binary file",
            "content": {media_type: {"schema": dict(_BINARY_SCHEMA)} for media_type in media_types},
        }
    if include_no_content:
        responses[204] = {"description": "No file is available"}
    return responses


def event_stream_response_docs() -> dict[int, dict[str, Any]]:
    """Describe an SSE response without an empty application/json schema."""

    return {
        200: {
            "description": "Server-sent event stream",
            "content": {"text/event-stream": {"schema": dict(_EVENT_STREAM_SCHEMA)}},
        }
    }


__all__ = ["binary_response_docs", "event_stream_response_docs"]
