from __future__ import annotations

from typing import Any

from backend.app.domains.assets.image_cluster_query_batches import iter_image_cluster_query_batches


def collect_active_image_embeddings(
    conn,
    assets: list[dict[str, Any]],
    *,
    model_id: str,
    qdrant_collection: str,
) -> tuple[list[dict[str, Any]], set[str]]:
    if not assets:
        return [], set()
    asset_ids = [str(row["asset_id"]) for row in assets]
    rows: list[Any] = []
    for batch in iter_image_cluster_query_batches(list(dict.fromkeys(asset_ids))):
        placeholders = ",".join("?" for _item in batch)
        rows.extend(
            conn.execute(
                f"""
                SELECT e.embedding_id, e.asset_id, e.segment_id, e.model_id, e.qdrant_collection,
                       e.vector_dim, e.content_signature
                FROM embeddings e
                JOIN segments s ON s.segment_id=e.segment_id
                JOIN assets a ON a.asset_id=e.asset_id
                WHERE e.asset_id IN ({placeholders})
                  AND e.model_id=?
                  AND e.qdrant_collection=?
                  AND e.status='active'
                  AND e.content_signature=a.content_signature
                  AND s.segment_type='image_primary'
                  AND s.status='active'
                ORDER BY e.updated_at DESC
                """,
                (*batch, model_id, qdrant_collection),
            ).fetchall()
        )
    seen: set[str] = set()
    embeddings: list[dict[str, Any]] = []
    for row in rows:
        asset_id = str(row["asset_id"])
        if asset_id in seen:
            continue
        seen.add(asset_id)
        embeddings.append(dict(row))
    missing = set(asset_ids) - seen
    order = {asset_id: index for index, asset_id in enumerate(asset_ids)}
    return sorted(embeddings, key=lambda item: order.get(str(item["asset_id"]), len(order))), missing
