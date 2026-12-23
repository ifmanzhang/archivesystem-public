from __future__ import annotations

import sqlite3
import unittest

from backend.app.core.errors import NotFoundError
from backend.app.domains.assets.asset_listing_query import AssetListQuery
from backend.app.domains.assets.saved_views import (
    build_quick_view_filter_scope,
    count_quick_view_assets,
    create_saved_view,
    delete_saved_view,
    ensure_saved_views_schema,
    list_builtin_quick_views,
    list_quick_view_asset_ids,
    list_saved_views,
    saved_view_asset_listing_params,
    update_saved_view,
)
from backend.app.domains.assets.asset_listing import list_assets
from backend.app.domains.thumbnails.derivatives import CURRENT_THUMBNAIL_GENERATION_METHODS
from backend.app.infrastructure.sqlite.schema import SCHEMA


MODEL_ID = "model-test"
QDRANT_COLLECTION = "collection-test"
NOW = "2026-05-28 12:00:00"


def make_conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    ensure_saved_views_schema(conn)
    conn.execute(
        """
        INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path, status)
        VALUES ('root-1', 'Root', '/library', '/sidecar', 'active')
        """
    )
    return conn


def add_asset(
    conn,
    asset_id: str,
    *,
    relative_path: str | None = None,
    media_type: str = "image",
    file_format: str = "jpg",
    file_status: str = "online",
    created_at: str = "2026-04-01 00:00:00",
    updated_at: str = "2026-04-01 00:00:00",
    normal_exif: bool = True,
    current_thumbnail: bool = True,
    current_embedding: bool = True,
) -> None:
    relative_path = relative_path or f"{asset_id}.{file_format}"
    camera_model = "Camera" if normal_exif and media_type == "image" else None
    conn.execute(
        """
        INSERT INTO assets(
          asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
          file_format, media_type, camera_model, scan_status, file_status,
          content_signature, created_at, updated_at
        )
        VALUES (?, 'root-1', ?, ?, 100, 1, ?, ?, ?, 'indexed', ?, ?, ?, ?)
        """,
        (
            asset_id,
            relative_path,
            f"hash-{asset_id}",
            file_format,
            media_type,
            camera_model,
            file_status,
            f"sig-{asset_id}",
            created_at,
            updated_at,
        ),
    )
    if normal_exif and media_type == "image":
        conn.execute(
            "INSERT INTO asset_metadata(asset_id, key, value) VALUES (?, 'iso', '100')",
            (asset_id,),
        )
    if current_thumbnail and media_type == "image":
        method = sorted(CURRENT_THUMBNAIL_GENERATION_METHODS)[0]
        conn.execute(
            """
            INSERT INTO derived_artifacts(
              artifact_id, asset_id, artifact_type, relative_path, generation_method, size_bytes
            )
            VALUES (?, ?, 'thumbnail', ?, ?, 256)
            """,
            (f"thumb-{asset_id}", asset_id, f"thumbs/{asset_id}.jpg", method),
        )
    if current_embedding and media_type == "image":
        conn.execute(
            """
            INSERT INTO segments(segment_id, asset_id, segment_type, locator_json)
            VALUES (?, ?, 'image_primary', '{"role":"primary"}')
            """,
            (f"seg-{asset_id}", asset_id),
        )
        conn.execute(
            """
            INSERT INTO embeddings(
              embedding_id, asset_id, segment_id, model_id, qdrant_collection,
              status, vector_dim, content_signature
            )
            VALUES (?, ?, ?, ?, ?, 'active', 32, ?)
            """,
            (
                f"embed-{asset_id}",
                asset_id,
                f"seg-{asset_id}",
                MODEL_ID,
                QDRANT_COLLECTION,
                f"sig-{asset_id}",
            ),
        )


class SavedViewsTests(unittest.TestCase):
    def test_saved_view_crud_and_listing_params(self) -> None:
        conn = make_conn()
        try:
            created = create_saved_view(
                conn,
                name="  Camera selects  ",
                kind="saved_search",
                query_json={
                    "query": "beach",
                    "media_types": ["image"],
                    "camera_model_include": ["X100V"],
                    "ignored": "drop",
                    "page_size": 500,
                },
                sort_by="shot_at",
                sort_dir="asc",
            )

            self.assertEqual("Camera selects", created["name"])
            self.assertEqual("saved_search", created["kind"])
            self.assertEqual("shot_at", created["sort_by"])
            self.assertEqual([created["saved_view_id"]], [item["saved_view_id"] for item in list_saved_views(conn)])

            params = saved_view_asset_listing_params(conn, created["saved_view_id"])
            self.assertEqual(
                {
                    "query": "beach",
                    "media_types": ["image"],
                    "camera_model_include": ["X100V"],
                    "page_size": 200,
                    "sort_by": "shot_at",
                    "sort_dir": "asc",
                },
                params,
            )

            updated = update_saved_view(conn, created["saved_view_id"], name="Renamed", sort_dir="desc")
            self.assertEqual("Renamed", updated["name"])
            self.assertEqual("desc", updated["sort_dir"])

            delete_saved_view(conn, created["saved_view_id"])
            self.assertEqual([], list_saved_views(conn))
            with self.assertRaises(NotFoundError):
                delete_saved_view(conn, created["saved_view_id"])
        finally:
            conn.close()

    def test_builtin_quick_view_conditions_and_queries(self) -> None:
        conn = make_conn()
        try:
            add_asset(conn, "recent", created_at="2026-05-20 09:00:00", updated_at="2026-05-20 09:00:00")
            add_asset(conn, "old", created_at="2026-04-01 09:00:00", updated_at="2026-04-01 09:00:00")
            add_asset(conn, "no-thumb", current_thumbnail=False)
            add_asset(conn, "jpeg-no-exif", normal_exif=False)
            add_asset(conn, "raw-no-exif", file_format="dng", normal_exif=False)
            add_asset(conn, "no-vector", current_embedding=False)
            add_asset(conn, "missing-file", media_type="video", file_format="mp4", file_status="missing")

            quick_ids = [item["quick_view_id"] for item in list_builtin_quick_views()]
            self.assertEqual(
                ["recent_imports", "missing_thumbnails", "missing_exif", "missing_vectors", "missing_files"],
                quick_ids,
            )

            vector_scope = build_quick_view_filter_scope(
                "missing_vectors",
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
            )
            self.assertTrue(any("embeddings" in clause for clause in vector_scope["clauses"]))
            self.assertIn(MODEL_ID, vector_scope["params"])
            self.assertIn(QDRANT_COLLECTION, vector_scope["params"])

            self.assertEqual(["recent"], quick_asset_ids(conn, "recent_imports"))
            self.assertEqual(["no-thumb"], quick_asset_ids(conn, "missing_thumbnails"))
            self.assertEqual(["raw-no-exif"], quick_asset_ids(conn, "missing_exif"))
            self.assertEqual(["no-vector"], quick_asset_ids(conn, "missing_vectors"))
            self.assertEqual(["missing-file"], quick_asset_ids(conn, "missing_files"))
            self.assertEqual(1, quick_asset_count(conn, "missing_vectors"))
        finally:
            conn.close()

    def test_asset_listing_applies_saved_and_quick_views(self) -> None:
        conn = make_conn()
        try:
            add_asset(conn, "jpeg-a", relative_path="a.jpg", file_format="jpg")
            add_asset(conn, "raw-b", relative_path="b.dng", file_format="dng")
            add_asset(conn, "no-thumb", relative_path="c.jpg", file_format="jpg", current_thumbnail=False)
            view = create_saved_view(
                conn,
                name="JPG only",
                query_json={"file_format": "jpg"},
                sort_by="filename",
                sort_dir="asc",
            )

            saved_result = list_assets(
                conn,
                AssetListQuery(saved_view_id=view["saved_view_id"]),
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
                public_asset=public_asset_id,
            )
            self.assertEqual(["jpeg-a", "no-thumb"], [item["asset_id"] for item in saved_result["items"]])

            quick_result = list_assets(
                conn,
                AssetListQuery(quick_view_id="missing_thumbnails"),
                model_id=MODEL_ID,
                qdrant_collection=QDRANT_COLLECTION,
                public_asset=public_asset_id,
            )
            self.assertEqual(["no-thumb"], [item["asset_id"] for item in quick_result["items"]])
        finally:
            conn.close()


def quick_asset_ids(conn, quick_view_id: str) -> list[str]:
    return list_quick_view_asset_ids(
        conn,
        quick_view_id,
        model_id=MODEL_ID,
        qdrant_collection=QDRANT_COLLECTION,
        now=NOW,
    )


def quick_asset_count(conn, quick_view_id: str) -> int:
    return count_quick_view_assets(
        conn,
        quick_view_id,
        model_id=MODEL_ID,
        qdrant_collection=QDRANT_COLLECTION,
        now=NOW,
    )


def public_asset_id(row) -> dict[str, str]:
    return {"asset_id": str(row["asset_id"])}


if __name__ == "__main__":
    unittest.main()
