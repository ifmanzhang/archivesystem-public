from __future__ import annotations

from typing import NotRequired, TypedDict


class EmbedderStatusDto(TypedDict, total=False):
    torch_available: bool
    error: NotRequired[str]
    device: str
    cuda_available: bool
    torch_version: NotRequired[str | None]
    cuda_version: NotRequired[str | None]
    device_count: NotRequired[int]
    device_name: NotRequired[str]
