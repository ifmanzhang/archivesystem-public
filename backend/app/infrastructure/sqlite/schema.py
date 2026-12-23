from __future__ import annotations

from .schema_assets import ASSET_SCHEMA
from .schema_core import CORE_SCHEMA
from .schema_job_runtime import JOB_RUNTIME_SCHEMA
from .schema_relink import RELINK_SCHEMA
from .schema_storage import STORAGE_SCHEMA
from .schema_video import VIDEO_SCHEMA

SCHEMA_PARTS = (
    CORE_SCHEMA,
    ASSET_SCHEMA,
    JOB_RUNTIME_SCHEMA,
    VIDEO_SCHEMA,
    STORAGE_SCHEMA,
    RELINK_SCHEMA,
)

SCHEMA = "\n\n".join(part.strip() for part in SCHEMA_PARTS) + "\n"

__all__ = ["SCHEMA", "SCHEMA_PARTS"]
