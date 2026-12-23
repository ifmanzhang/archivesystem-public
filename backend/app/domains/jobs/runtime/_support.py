from __future__ import annotations

import json
from typing import Any, Iterable

from backend.app.core.errors import NotFoundError


def _json(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _json_dict(value: Any) -> str:
    return _json(value or {}) or "{}"


def _load_json_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    try:
        loaded = json.loads(str(value))
    except (TypeError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _unique_ids(values: Iterable[str]) -> list[str]:
    unique: list[str] = []
    seen: set[str] = set()
    for value in values:
        normalized = str(value)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        unique.append(normalized)
    return unique


def _row_dict(row) -> dict[str, Any]:
    if not row:
        raise NotFoundError("job not found")
    return dict(row)


__all__ = ["_json", "_json_dict", "_load_json_dict", "_row_dict", "_unique_ids"]
