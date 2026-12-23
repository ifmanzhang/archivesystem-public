from __future__ import annotations

from pathlib import Path
from typing import Callable

from backend.app.core.ids import asset_id_for
from backend.app.media_types import content_signature_for
from backend.app.infrastructure.exiftool.metadata import extract_metadata
from backend.app.domains.scanner.scanner_embeddings import ensure_primary_image_embedding_tasks
from backend.app.domains.scanner.scanner_db import replace_metadata
from backend.app.domains.scanner.scanner_models import FileIndexResult, ThumbnailTask
from backend.app.core.security import path_hash, relative_to_root
from backend.app.domains.assets.shot_dates import materialized_shot_date_fields


def index_file(
    conn,
    *,
    root_id: str,
    root_path: Path,
    sidecar_path: Path,
    file_path: Path,
    media_type: str,
    vector_store,
    embedder,
    qdrant_collection: str,
    vector_dim: int,
    exiftool_path: Path | None = None,
    generate_thumbnails: bool = True,
    generate_embeddings: bool = True,
    extract_file_metadata: bool = True,
    extract_metadata_func: Callable[..., tuple[dict[str, str], str | None]] = extract_metadata,
) -> FileIndexResult:
    del sidecar_path
    relative_path = relative_to_root(root_path, file_path)
    asset_id = asset_id_for(root_id, relative_path)
    signature = content_signature_for(file_path)
    stat = file_path.stat()
    existing = conn.execute(
        "SELECT asset_id, content_signature FROM assets WHERE root_id=? AND relative_path=?",
        (root_id, relative_path),
    ).fetchone()
    result = "unchanged" if existing and existing["content_signature"] == signature else "updated"
    if existing is None:
        result = "created"

    if extract_file_metadata:
        metadata, metadata_error = extract_metadata_func(file_path, exiftool_path)
        scan_status = "metadata_only" if metadata_error else "indexed"
    else:
        metadata, metadata_error = {}, None
        scan_status = "metadata_pending"
    file_format = metadata.get("file_format") or file_path.suffix.lower().lstrip(".") or "unknown"
    shot_at = metadata.get("shot_at")
    shot_dates = materialized_shot_date_fields(shot_at)
    conn.execute(
        """
        INSERT INTO assets(
          asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
          file_format, media_type, camera_make, camera_model, lens_model, shot_at,
          shot_date, shot_year, shot_month, shot_day,
          scan_status, scan_error, file_status, content_signature, last_seen_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'online', ?, CURRENT_TIMESTAMP)
        ON CONFLICT(root_id, relative_path) DO UPDATE SET
          absolute_path_hash=excluded.absolute_path_hash,
          size_bytes=excluded.size_bytes,
          mtime_ns=excluded.mtime_ns,
          file_format=excluded.file_format,
          media_type=excluded.media_type,
          camera_make=excluded.camera_make,
          camera_model=excluded.camera_model,
          lens_model=excluded.lens_model,
          shot_at=excluded.shot_at,
          shot_date=excluded.shot_date,
          shot_year=excluded.shot_year,
          shot_month=excluded.shot_month,
          shot_day=excluded.shot_day,
          scan_status=excluded.scan_status,
          scan_error=excluded.scan_error,
          file_status='online',
          missing_since=NULL,
          last_seen_at=CURRENT_TIMESTAMP,
          content_signature=excluded.content_signature,
          updated_at=CURRENT_TIMESTAMP
        """,
        (
            asset_id,
            root_id,
            relative_path,
            path_hash(file_path),
            stat.st_size,
            stat.st_mtime_ns,
            file_format,
            media_type,
            metadata.get("camera_make"),
            metadata.get("camera_model"),
            metadata.get("lens_model"),
            shot_at,
            shot_dates["shot_date"],
            shot_dates["shot_year"],
            shot_dates["shot_month"],
            shot_dates["shot_day"],
            scan_status,
            metadata_error,
            signature,
        ),
    )
    replace_metadata(conn, asset_id, metadata)

    embedding_tasks = []
    thumbnail_task = None
    if media_type == "image":
        if generate_embeddings:
            embedding_tasks = ensure_primary_image_embedding_tasks(
                conn,
                asset_id=asset_id,
                file_path=file_path,
                content_signature=signature,
                vector_store=vector_store,
                embedder=embedder,
                qdrant_collection=qdrant_collection,
                vector_dim=vector_dim,
            )
        if generate_thumbnails:
            thumbnail_task = ThumbnailTask(asset_id=asset_id, file_path=file_path)

    conn.commit()
    return FileIndexResult(result, embedding_tasks[0] if embedding_tasks else None, thumbnail_task, embedding_tasks)
