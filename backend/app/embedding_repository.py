from __future__ import annotations


class EmbeddingRepository:
    def __init__(self, conn):
        self.conn = conn

    def active_image_embedding_exists(
        self,
        *,
        asset_id: str,
        model_id: str,
        qdrant_collection: str,
        content_signature: str,
    ) -> bool:
        row = self.conn.execute(
            """
            SELECT 1
            FROM embeddings
            WHERE asset_id=?
              AND model_id=?
              AND qdrant_collection=?
              AND status='active'
              AND content_signature=?
            LIMIT 1
            """,
            (asset_id, model_id, qdrant_collection, content_signature),
        ).fetchone()
        return bool(row)

    def active_video_keyframe_embedding_exists(
        self,
        *,
        asset_id: str,
        model_id: str,
        qdrant_collection: str,
        segment_type: str,
    ) -> bool:
        row = self.conn.execute(
            """
            SELECT 1
            FROM embeddings e
            JOIN segments s ON s.segment_id=e.segment_id
            WHERE e.asset_id=?
              AND e.model_id=?
              AND e.qdrant_collection=?
              AND e.status='active'
              AND s.segment_type=?
              AND s.status='active'
            LIMIT 1
            """,
            (asset_id, model_id, qdrant_collection, segment_type),
        ).fetchone()
        return bool(row)
