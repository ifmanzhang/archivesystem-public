from __future__ import annotations


def create_video_indexes(conn) -> None:
    conn.execute("CREATE INDEX IF NOT EXISTS idx_segments_asset ON segments(asset_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_segments_type ON segments(segment_type)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_embeddings_asset ON embeddings(asset_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_embeddings_segment_model ON embeddings(segment_id, model_id)")


__all__ = ["create_video_indexes"]
