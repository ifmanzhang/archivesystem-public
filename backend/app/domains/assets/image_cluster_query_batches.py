from __future__ import annotations

from collections.abc import Iterator
from typing import TypeVar


IMAGE_CLUSTER_QUERY_BATCH_SIZE = 256

ItemT = TypeVar("ItemT")


def iter_image_cluster_query_batches(
    values: list[ItemT],
    *,
    size: int = IMAGE_CLUSTER_QUERY_BATCH_SIZE,
) -> Iterator[list[ItemT]]:
    safe_size = max(1, int(size))
    for start in range(0, len(values), safe_size):
        yield values[start : start + safe_size]


__all__ = ["IMAGE_CLUSTER_QUERY_BATCH_SIZE", "iter_image_cluster_query_batches"]
