from __future__ import annotations

from typing import Any

from ._base import ResponseContractModel


class StatusResponse(ResponseContractModel):
    unlocked: bool
    encrypted: bool
    qdrant_collection: str
    model_id: str
    embedding_backend: str | None = None
    openclip_worker_process: bool | None = None
    embedding_dim: int | None = None
    bind_host: str
    compute: dict[str, Any] | None = None


class UnlockResponse(ResponseContractModel):
    unlocked: bool
    encrypted: bool
    collection: str


class ShutdownPrepareResponse(ResponseContractModel):
    ok: bool
