from __future__ import annotations

VIDEO_SCHEMA = """
CREATE TABLE IF NOT EXISTS segments (
  segment_id TEXT PRIMARY KEY,
  asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
  segment_type TEXT NOT NULL,
  locator_json TEXT NOT NULL,
  ordinal INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'active',
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(asset_id, segment_type, locator_json)
);

CREATE TABLE IF NOT EXISTS embeddings (
  embedding_id TEXT PRIMARY KEY,
  asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
  segment_id TEXT NOT NULL REFERENCES segments(segment_id) ON DELETE CASCADE,
  model_id TEXT NOT NULL,
  qdrant_collection TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'active',
  vector_dim INTEGER NOT NULL,
  content_signature TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(segment_id, model_id, qdrant_collection)
);
"""

__all__ = ["VIDEO_SCHEMA"]
