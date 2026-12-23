from __future__ import annotations

from pydantic import BaseModel


class RequestContractModel(BaseModel):
    """Extensible request policy retained for existing public payloads."""

    class Config:
        extra = "allow"


class IgnoreExtraRequestModel(BaseModel):
    """Accept but discard unknown request fields for legacy BaseModel routes."""

    class Config:
        extra = "ignore"


class ResponseContractModel(BaseModel):
    """Keep undeclared service fields visible for response compatibility."""

    class Config:
        extra = "allow"
