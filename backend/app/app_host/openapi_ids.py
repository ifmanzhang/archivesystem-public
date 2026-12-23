from __future__ import annotations

from collections.abc import Callable
import re

from fastapi.routing import APIRoute


_PARAMETER_SEGMENT = re.compile(r"^\{(?P<name>[^{}]+)\}$")
_NON_IDENTIFIER = re.compile(r"[^a-z0-9]+")


def operation_id_for(method: str, path: str) -> str:
    """Return a readable operation id derived only from the HTTP contract."""

    normalized_method = method.strip().lower()
    if not normalized_method or not normalized_method.isalpha():
        raise RuntimeError(f"unsupported OpenAPI method for operation id: {method!r}")
    parts: list[str] = []
    for raw_segment in path.strip("/").split("/"):
        if not raw_segment:
            continue
        parameter = _PARAMETER_SEGMENT.fullmatch(raw_segment)
        if parameter:
            name = _normalize_identifier(parameter.group("name"))
            if not name:
                raise RuntimeError(f"empty OpenAPI path parameter in {path!r}")
            parts.append(f"by_{name}")
            continue
        segment = _normalize_identifier(raw_segment)
        if not segment:
            raise RuntimeError(f"empty normalized OpenAPI path segment in {path!r}")
        parts.append(segment)
    return f"{normalized_method}_{'_'.join(parts) if parts else 'root'}"


def create_operation_id_generator() -> Callable[[APIRoute], str]:
    """Create one collision-checking generator for a FastAPI application."""

    identities: dict[str, tuple[str, str]] = {}

    def generate(route: APIRoute) -> str:
        methods = sorted(
            str(method).lower()
            for method in (route.methods or set())
            if str(method).upper() not in {"HEAD", "OPTIONS"}
        )
        if len(methods) != 1:
            raise RuntimeError(
                f"OpenAPI route {route.path!r} must expose exactly one method, got {methods!r}"
            )
        identity = (methods[0], route.path)
        operation_id = operation_id_for(*identity)
        previous = identities.get(operation_id)
        if previous is not None:
            raise RuntimeError(
                f"OpenAPI operation id collision for {operation_id!r}: {previous!r} and {identity!r}"
            )
        identities[operation_id] = identity
        return operation_id

    return generate


def _normalize_identifier(value: str) -> str:
    return _NON_IDENTIFIER.sub("_", value.strip().lower()).strip("_")


__all__ = ["create_operation_id_generator", "operation_id_for"]
