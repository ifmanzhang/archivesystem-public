from __future__ import annotations

from pathlib import Path

from backend.app.dtos.vector import VectorPayload
from backend.app.core.ids import embedding_id_for
from backend.app.infrastructure.vector_store import InMemoryVectorStore, QdrantVectorStore
from backend.app.domains.video.video_dtos import VideoAssetRow, VideoEmbeddingPayload, VideoKeyframeRecord
from backend.app.domains.video.keyframes.video_keyframes import load_video_keyframes
from backend.app.domains.video.video_models import VIDEO_KEYFRAME_SEGMENT



def embed_video_keyframes(
    conn,
    *,
    asset: VideoAssetRow,
    derived_dir: Path,
    vector_store: InMemoryVectorStore | QdrantVectorStore,
    embedder,
    qdrant_collection: str,
    vector_dim: int,
    keyframes: list[VideoKeyframeRecord] | None = None,
) -> int:
    keyframes = keyframes if keyframes is not None else load_video_keyframes(conn, asset=asset, derived_dir=derived_dir)
    keyframes = [item for item in keyframes if Path(item["path"]).exists()]
    if not keyframes:
        raise RuntimeError("No video_keyframe artifacts available for embedding")
    vector_store.ensure_collection(qdrant_collection, vector_dim)
    vectors = embedder.embed_files_batch([(Path(item["path"]), item["signature"]) for item in keyframes])
    created_at = str(conn.execute("SELECT CURRENT_TIMESTAMP AS now").fetchone()["now"])
    points: list[tuple[str, list[float], VectorPayload]] = []
    for item, (_returned_path, vector) in zip(keyframes, vectors):
        locator = item["locator"]
        segment_id = item["segment_id"]
        signature = item["signature"]
        embedding_id = embedding_id_for(segment_id, embedder.model_id, qdrant_collection, signature)
        payload: VideoEmbeddingPayload = {
            "asset_id": asset["asset_id"],
            "segment_id": segment_id,
            "model_id": embedder.model_id,
            "media_type": "video",
            "segment_type": VIDEO_KEYFRAME_SEGMENT,
            "shot_index": locator.get("shot_index"),
            "segment_index": locator.get("segment_index"),
            "source_segment_type": locator.get("source_segment_type"),
            "start_ms": locator.get("start_ms"),
            "end_ms": locator.get("end_ms"),
            "keyframe_ms": locator.get("keyframe_ms"),
            "created_at": created_at,
        }
        points.append(
            (
                embedding_id,
                vector,
                payload,
            )
        )
        conn.execute(
            """
            INSERT INTO embeddings(
              embedding_id, asset_id, segment_id, model_id, qdrant_collection,
              status, vector_dim, content_signature
            )
            VALUES (?, ?, ?, ?, ?, 'active', ?, ?)
            ON CONFLICT(segment_id, model_id, qdrant_collection) DO UPDATE SET
              embedding_id=excluded.embedding_id,
              asset_id=excluded.asset_id,
              status='active',
              vector_dim=excluded.vector_dim,
              content_signature=excluded.content_signature,
              updated_at=CURRENT_TIMESTAMP
            """,
            (embedding_id, asset["asset_id"], segment_id, embedder.model_id, qdrant_collection, vector_dim, signature),
        )
    vector_store.upsert_embeddings(qdrant_collection, points)
    return len(points)


