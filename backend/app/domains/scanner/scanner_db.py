from __future__ import annotations

from pathlib import Path

from backend.app.core.ids import asset_id_for
from backend.app.media_types import content_signature_for
from backend.app.core.security import path_hash, relative_to_root


def replace_metadata(conn, asset_id: str, metadata: dict[str, str]) -> None:
    conn.execute("DELETE FROM asset_metadata WHERE asset_id=?", (asset_id,))
    for key, value in sorted(metadata.items()):
        if value:
            conn.execute(
                "INSERT INTO asset_metadata(asset_id, key, value) VALUES (?, ?, ?)",
                (asset_id, key, value),
            )


def record_failed_file(
    conn,
    root_id: str,
    root_path: Path,
    file_path: Path,
    media_type: str,
    error_message: str,
) -> None:
    relative_path = relative_to_root(root_path, file_path)
    asset_id = asset_id_for(root_id, relative_path)
    stat = file_path.stat()
    conn.execute(
        """
        INSERT INTO assets(
          asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
          file_format, media_type, scan_status, scan_error, file_status, content_signature, last_seen_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'failed', ?, 'online', ?, CURRENT_TIMESTAMP)
        ON CONFLICT(root_id, relative_path) DO UPDATE SET
          absolute_path_hash=excluded.absolute_path_hash,
          size_bytes=excluded.size_bytes,
          mtime_ns=excluded.mtime_ns,
          file_format=excluded.file_format,
          media_type=excluded.media_type,
          scan_status='failed',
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
            file_path.suffix.lower().lstrip(".") or "unknown",
            media_type,
            error_message,
            content_signature_for(file_path),
        ),
    )
    conn.commit()


def mark_asset_failed(conn, asset_id: str, error_message: str) -> None:
    conn.execute(
        "UPDATE assets SET scan_status='failed', scan_error=?, updated_at=CURRENT_TIMESTAMP WHERE asset_id=?",
        (error_message, asset_id),
    )
    conn.commit()


def mark_asset_thumbnail_failed(conn, asset_id: str, error_message: str, *, commit: bool = True) -> None:
    conn.execute(
        """
        UPDATE assets
        SET scan_error=?,
            updated_at=CURRENT_TIMESTAMP
        WHERE asset_id=?
        """,
        (error_message, asset_id),
    )
    if commit:
        conn.commit()
