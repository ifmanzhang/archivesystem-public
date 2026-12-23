from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from backend.app.domains.assets.asset_filters import shot_date_facet
from backend.app.domains.assets.asset_listing_query import AssetFilterQuery, build_asset_filter_scope
from backend.app.domains.assets.shot_dates import materialized_shot_date_fields
from backend.app.infrastructure.sqlite.database import connect_database, init_schema


class AssetShotDateTest(unittest.TestCase):
    def test_normalization_accepts_supported_timestamp_forms_and_rejects_invalid_values(self) -> None:
        self.assertEqual(
            {
                "shot_date": "2024-05-06",
                "shot_year": "2024",
                "shot_month": "05",
                "shot_day": "06",
            },
            materialized_shot_date_fields("2024-05-06T12:00:00"),
        )
        self.assertEqual(
            "2024-05-06",
            materialized_shot_date_fields("2024:05:06 12:00:00")["shot_date"],
        )
        self.assertEqual(
            {"shot_date": None, "shot_year": None, "shot_month": None, "shot_day": None},
            materialized_shot_date_fields("not-a-date"),
        )
        self.assertIsNone(materialized_shot_date_fields(None)["shot_year"])

    def test_materialized_date_filter_and_facet_results_match_asset_dates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            conn = connect_database(Path(tmp) / "archive.db")
            try:
                init_schema(conn)
                conn.execute(
                    """
                    INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path)
                    VALUES ('root-1', 'Root', 'C:/Root', 'C:/Root/.archive')
                    """
                )
                for asset_id, relative_path, shot_at in (
                    ("asset-1", "a.jpg", "2024-01-02T10:00:00"),
                    ("asset-2", "b.jpg", "2024-02-03T10:00:00"),
                    ("asset-3", "c.jpg", "2023-01-02T10:00:00"),
                ):
                    dates = materialized_shot_date_fields(shot_at)
                    conn.execute(
                        """
                        INSERT INTO assets(
                          asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
                          file_format, media_type, shot_at, shot_date, shot_year, shot_month,
                          shot_day, content_signature
                        )
                        VALUES (?, 'root-1', ?, ?, 10, 1, 'jpg', 'image', ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            asset_id,
                            relative_path,
                            f"hash-{asset_id}",
                            shot_at,
                            dates["shot_date"],
                            dates["shot_year"],
                            dates["shot_month"],
                            dates["shot_day"],
                            f"sig-{asset_id}",
                        ),
                    )

                scope = build_asset_filter_scope(AssetFilterQuery(shot_year_include=["2024"]))
                rows = conn.execute(
                    f"""
                    SELECT relative_path
                    FROM assets a
                    JOIN library_roots r ON r.root_id=a.root_id
                    WHERE {" AND ".join(scope["clauses"])}
                    ORDER BY relative_path
                    """,
                    scope["params"],
                ).fetchall()
                facets = shot_date_facet(conn, "year", ["r.status='active'"], [])
            finally:
                conn.close()

        self.assertEqual(["a.jpg", "b.jpg"], [row["relative_path"] for row in rows])
        self.assertEqual(
            [{"value": "2023", "count": 1}, {"value": "2024", "count": 2}],
            facets,
        )


if __name__ == "__main__":
    unittest.main()
