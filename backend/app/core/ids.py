from __future__ import annotations

import json
from uuid import UUID, uuid4, uuid5


ARCHIVE_NAMESPACE = UUID("3943b9e1-6416-4581-a2f4-d260706ad0ee")


def new_id() -> str:
    return str(uuid4())


def normalize_relative_path(relative_path: str) -> str:
    return relative_path.replace("\\", "/").strip("/")


def asset_id_for(root_id: str, relative_path: str) -> str:
    normalized = normalize_relative_path(relative_path).lower()
    return str(uuid5(ARCHIVE_NAMESPACE, f"asset:{root_id}:{normalized}"))


def segment_id_for(asset_id: str, segment_type: str, locator: dict) -> str:
    locator_key = json.dumps(locator, sort_keys=True, separators=(",", ":"))
    return str(uuid5(ARCHIVE_NAMESPACE, f"segment:{asset_id}:{segment_type}:{locator_key}"))


def embedding_id_for(
    segment_id: str,
    model_id: str,
    qdrant_collection: str,
    content_signature: str,
) -> str:
    return str(
        uuid5(
            ARCHIVE_NAMESPACE,
            f"embedding:{segment_id}:{model_id}:{qdrant_collection}:{content_signature}",
        )
    )

