from __future__ import annotations

from typing import Any

from backend.app.infrastructure.sqlite.database import rows_to_dicts
from backend.app.dtos.asset import AssetPublic, AssetSegmentRow, AssetThumbnailArtifactRow


class AssetRepository:
    def __init__(self, conn):
        self.conn = conn

    def active_asset_with_root(self, asset_id: str) -> AssetPublic | None:
        return self.conn.execute(
            """
            SELECT a.*, r.display_name AS root_name
            FROM assets a
            JOIN library_roots r ON r.root_id = a.root_id
            WHERE a.asset_id=? AND r.status='active'
            """,
            (asset_id,),
        ).fetchone()

    def asset_tags(self, asset_id: str) -> list[str]:
        return [
            item["tag"]
            for item in self.conn.execute(
                "SELECT tag FROM asset_tags WHERE asset_id=? ORDER BY tag",
                (asset_id,),
            )
        ]

    def asset_metadata(self, asset_id: str) -> dict[str, str]:
        return {
            item["key"]: item["value"]
            for item in self.conn.execute(
                "SELECT key, value FROM asset_metadata WHERE asset_id=? ORDER BY key",
                (asset_id,),
            )
        }

    def asset_segments(self, asset_id: str) -> list[AssetSegmentRow]:
        return rows_to_dicts(
            self.conn.execute(
                "SELECT segment_id, segment_type, locator_json, status, created_at FROM segments WHERE asset_id=?",
                (asset_id,),
            ).fetchall()
        )

    def thumbnail_artifact(self, asset_id: str) -> AssetThumbnailArtifactRow | None:
        return self.conn.execute(
            """
            SELECT COALESCE(d.artifact_path, d.relative_path) AS artifact_path,
                   d.artifact_path AS stored_artifact_path,
                   d.relative_path,
                   d.generation_method,
                   r.sidecar_path
            FROM derived_artifacts d
            JOIN assets a ON a.asset_id = d.asset_id
            JOIN library_roots r ON r.root_id = a.root_id
            WHERE d.asset_id=? AND d.artifact_type IN ('thumbnail', 'thumbnail_jpeg') AND r.status='active'
            """,
            (asset_id,),
        ).fetchone()

    def thumbnail_artifacts_for_root(self, root_id: str, *, folder_path: str | None = None) -> list[AssetThumbnailArtifactRow]:
        normalized_folder = folder_path.replace("\\", "/").strip("/") if folder_path else ""
        folder_clause = "AND a.relative_path LIKE ?" if normalized_folder else ""
        params: list[Any] = [root_id]
        if normalized_folder:
            params.append(f"{normalized_folder}/%")
        return self.conn.execute(
            f"""
            SELECT d.artifact_id,
                   COALESCE(d.artifact_path, d.relative_path) AS thumbnail_path,
                   d.artifact_path,
                   d.generation_method,
                   r.sidecar_path
            FROM derived_artifacts d
            JOIN assets a ON a.asset_id = d.asset_id
            JOIN library_roots r ON r.root_id = a.root_id
            WHERE a.root_id=? AND d.artifact_type IN ('thumbnail', 'thumbnail_jpeg')
              {folder_clause}
            """,
            params,
        ).fetchall()

