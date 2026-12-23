from __future__ import annotations

import sqlite3
from typing import Any

from backend.app.domains.assets.asset_query_utils import non_system_asset_clauses
from backend.app.infrastructure.sqlite.database import rows_to_dicts
from backend.app.dtos.root import (
    RootAssetFolderIndexRow,
    RootFolderIndexStateRow,
    RootFolderRow,
    RootPathRow,
    RootRecordDto,
    RootRepositoryRow,
)
from backend.app.core.ids import new_id


class RootRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def find_by_path_case_insensitive(self, root_path: str) -> RootRepositoryRow | None:
        return self.conn.execute(
            "SELECT * FROM library_roots WHERE lower(root_path)=lower(?)",
            (root_path,),
        ).fetchone()

    def get(self, root_id: str) -> RootRepositoryRow | None:
        return self.conn.execute("SELECT * FROM library_roots WHERE root_id=?", (root_id,)).fetchone()

    def active_or_offline_roots(self) -> list[RootRepositoryRow]:
        return rows_to_dicts(
            self.conn.execute(
                "SELECT * FROM library_roots WHERE status IN ('active', 'offline') ORDER BY created_at DESC"
            ).fetchall()
        )

    def active_or_offline_root_paths(self) -> list[RootPathRow]:
        return rows_to_dicts(
            self.conn.execute(
                "SELECT root_id, root_path, status FROM library_roots WHERE status IN ('active', 'offline')"
            ).fetchall()
        )

    def asset_signature(self, root_id: str, media_types: list[str] | None = None) -> tuple[int, str | None]:
        clauses = ["root_id=?", *non_system_asset_clauses()]
        params: list[Any] = [root_id]
        if media_types:
            placeholders = ",".join("?" for _ in media_types)
            clauses.append(f"media_type IN ({placeholders})")
            params.extend(media_types)
        row = self.conn.execute(
            f"""
            SELECT COUNT(*) AS asset_count, MAX(updated_at) AS max_updated_at
            FROM assets
            WHERE {" AND ".join(clauses)}
            """,
            params,
        ).fetchone()
        return (int(row["asset_count"] or 0), row["max_updated_at"])

    def folder_rows(self, root_id: str, media_types: list[str] | None = None) -> list[RootFolderRow]:
        count_column = "asset_count"
        if media_types == ["image"]:
            count_column = "image_count"
        elif media_types == ["video"]:
            count_column = "video_count"
        media_filter = f"AND {count_column}>0" if media_types else ""
        return self.conn.execute(
            f"""
            SELECT folder_path, name, parent_path, {count_column} AS asset_count
            FROM asset_folders
            WHERE root_id=? {media_filter}
            ORDER BY folder_path ASC
            """,
            (root_id,),
        ).fetchall()

    def file_status_counts(self, root_id: str, media_types: list[str] | None = None) -> dict[str, int]:
        clauses = ["root_id=?", *non_system_asset_clauses()]
        params: list[Any] = [root_id]
        if media_types:
            placeholders = ",".join("?" for _ in media_types)
            clauses.append(f"media_type IN ({placeholders})")
            params.extend(media_types)
        rows = self.conn.execute(
            f"""
            SELECT file_status, COUNT(*) AS count
            FROM assets
            WHERE {" AND ".join(clauses)}
            GROUP BY file_status
            """,
            params,
        ).fetchall()
        return {row["file_status"]: row["count"] for row in rows}

    def folder_index_state(self, root_id: str) -> RootFolderIndexStateRow | None:
        return self.conn.execute(
            """
            SELECT asset_count, max_asset_updated_at
            FROM asset_folder_state
            WHERE root_id=?
            """,
            (root_id,),
        ).fetchone()

    def root_folder_index_row(self, root_id: str) -> RootFolderIndexStateRow | None:
        return self.conn.execute(
            "SELECT asset_count, image_count, video_count, format_counts_json FROM asset_folders WHERE root_id=? AND folder_path=''",
            (root_id,),
        ).fetchone()

    def asset_rows_for_folder_index(self, root_id: str) -> list[RootAssetFolderIndexRow]:
        return self.conn.execute(
            f"""
            SELECT relative_path, media_type, file_format, camera_make, camera_model, lens_model,
                   shot_at, shot_year, shot_month, shot_day
            FROM assets
            WHERE root_id=? AND {" AND ".join(non_system_asset_clauses())}
            ORDER BY relative_path ASC
            """,
            (root_id,),
        ).fetchall()

    def reactivate(self, *, root_id: str, root_path: str, sidecar_path: str, display_name: str) -> RootRecordDto:
        self.conn.execute(
            """
            UPDATE library_roots
            SET status='active',
                root_path=?,
                sidecar_path=?,
                display_name=?
            WHERE root_id=?
            """,
            (root_path, sidecar_path, display_name, root_id),
        )
        return dict(self.get(root_id))

    def create(self, *, display_name: str, root_path: str, sidecar_path: str) -> RootRecordDto:
        root_id = new_id()
        self.conn.execute(
            """
            INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path)
            VALUES (?, ?, ?, ?)
            """,
            (root_id, display_name, root_path, sidecar_path),
        )
        return dict(self.get(root_id))

    def mark_active(self, root_id: str) -> None:
        self.conn.execute(
            """
            UPDATE library_roots
            SET status='active', last_seen_at=CURRENT_TIMESTAMP, offline_since=NULL
            WHERE root_id=?
            """,
            (root_id,),
        )

    def mark_offline(self, root_id: str) -> None:
        self.conn.execute(
            """
            UPDATE library_roots
            SET status='offline',
                offline_since=COALESCE(offline_since, CURRENT_TIMESTAMP)
            WHERE root_id=?
            """,
            (root_id,),
        )

