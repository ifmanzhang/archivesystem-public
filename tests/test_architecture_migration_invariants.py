from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import tempfile
import unittest

from backend.app.domains.assets.asset_listing import metadata_facets
from backend.app.domains.assets.shot_dates import materialized_shot_date_fields
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.domains.roots.folder_stats import cached_folder_facets
from backend.app.domains.roots.root_repository import RootRepository
from backend.app.domains.roots.root_tree_service import ensure_asset_folder_index
from backend.app.infrastructure.sqlite.database import connect_database, init_schema
from backend.app.infrastructure.sqlite.migration_ledger import NumberedMigration, run_numbered_migrations
from backend.app.infrastructure.sqlite.migrations_assets import migrate_asset_shot_date_columns


class MigrationInvariantTest(unittest.TestCase):
    def test_schema_initialization_is_idempotent_and_creates_current_tables_and_indexes(self) -> None:
        with _temporary_connection() as conn:
            init_schema(conn)
            init_schema(conn)

            tables = _sqlite_names(conn, "table")
            indexes = _sqlite_names(conn, "index")
            migrations = {int(row["version"]): row["name"] for row in conn.execute("SELECT version, name FROM schema_migrations").fetchall()}
            unique_asset_indexes = _unique_index_columns(conn)

        self.assertTrue(
            {
                "assets",
                "coverage_snapshots",
                "folder_facets",
                "job_events",
                "job_items",
                "jobs",
                "library_roots",
                "schema_migrations",
            }.issubset(tables)
        )
        self.assertTrue(
            {
                "idx_folder_facets_lookup",
                "idx_folder_facets_value",
                "idx_job_events_job_created",
                "idx_segments_asset",
                "uidx_job_items_identity_asset",
                "uidx_job_items_identity_path",
            }.issubset(indexes)
        )
        self.assertNotIn("idx_assets_root_path", indexes)
        self.assertNotIn("idx_assets_root_relative", indexes)
        self.assertIn(("root_id", "relative_path"), unique_asset_indexes)
        self.assertEqual("asset_shot_date_columns", migrations[45001])
        self.assertEqual("folder_facets_cache", migrations[50001])
        self.assertEqual("drop_duplicate_asset_root_path_indexes", migrations[56002])
        self.assertEqual("backfill_legacy_scan_jobs", migrations[59001])
        self.assertEqual("retire_legacy_scan_job_tables", migrations[59002])
        self.assertTrue({"scan_jobs", "scan_job_items", "job_lifecycle_events"}.isdisjoint(tables))

    def test_numbered_migration_runner_applies_each_version_once(self) -> None:
        calls: list[int] = []

        def apply_test_migration(conn) -> None:
            calls.append(1)
            conn.execute("CREATE TABLE migration_once_marker (id INTEGER PRIMARY KEY)")

        migration = NumberedMigration(990001, "test_migration_once", apply_test_migration)
        with _temporary_connection() as conn:
            init_schema(conn)
            run_numbered_migrations(conn, (migration,))
            run_numbered_migrations(conn, (migration,))
            ledger_rows = conn.execute("SELECT version, name FROM schema_migrations WHERE version=990001").fetchall()
            table_exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='migration_once_marker'").fetchone()

        self.assertEqual([1], calls)
        self.assertEqual([{"version": 990001, "name": "test_migration_once"}], [dict(row) for row in ledger_rows])
        self.assertIsNotNone(table_exists)

    def test_asset_shot_date_migration_backfills_existing_rows_and_is_repeatable(self) -> None:
        with _temporary_connection() as conn:
            init_schema(conn)
            _insert_root(conn)
            conn.execute(
                """
                INSERT INTO assets(
                  asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
                  file_format, media_type, shot_at, content_signature
                )
                VALUES ('asset-1', 'root-1', 'a.jpg', 'hash', 10, 1, 'jpg', 'image',
                        '2023-04-05T10:00:00', 'sig')
                """
            )
            conn.execute(
                """
                UPDATE assets
                SET shot_date=NULL, shot_year=NULL, shot_month=NULL, shot_day=NULL
                WHERE asset_id='asset-1'
                """
            )

            migrate_asset_shot_date_columns(conn)
            migrate_asset_shot_date_columns(conn)

            row = conn.execute("SELECT shot_date, shot_year, shot_month, shot_day FROM assets WHERE asset_id='asset-1'").fetchone()
            ledger = conn.execute("SELECT version, name FROM schema_migrations WHERE version=45001").fetchone()

        self.assertEqual(
            {"shot_date": "2023-04-05", "shot_year": "2023", "shot_month": "04", "shot_day": "05"},
            dict(row),
        )
        self.assertEqual({"version": 45001, "name": "asset_shot_date_columns"}, dict(ledger))

    def test_canonical_lifecycle_event_storage_is_idempotent_and_preserves_payload(self) -> None:
        with _temporary_connection() as conn:
            init_schema(conn)
            init_schema(conn)
            _insert_root(conn)
            runtime = JobRuntimeService(conn)
            runtime.create_job(job_id="job-1", job_kind="scan", root_id="root-1", phase="thumbnail")
            runtime.start_job("job-1", phase="thumbnail")
            runtime.request_pause("job-1")
            conn.commit()
            row = conn.execute(
                "SELECT * FROM job_events WHERE job_id='job-1' AND event_type='pause_requested'",
            ).fetchone()

        self.assertEqual("pause_requested", row["event_type"])
        self.assertEqual("running", row["previous_status"])
        self.assertEqual("pausing", row["next_status"])
        self.assertEqual("user", row["actor"])

    def test_folder_facet_cache_rebuild_and_fallbacks_return_equivalent_results(self) -> None:
        with _temporary_connection() as conn:
            init_schema(conn)
            _seed_assets(conn)
            signature = RootRepository(conn).asset_signature("root-1")
            ensure_asset_folder_index(
                conn,
                "root-1",
                signature,
                root_tree_cache={},
                root_tree_media_cache={},
            )

            facet_rows = conn.execute(
                """
                SELECT facet_type, facet_value, count
                FROM folder_facets
                WHERE root_id='root-1' AND folder_path='trip' AND media_type='image'
                """
            ).fetchall()
            table_facets = cached_folder_facets(conn, "root-1", "trip", ["image"])

            conn.execute("DELETE FROM folder_facets WHERE root_id='root-1'")
            json_facets = cached_folder_facets(conn, "root-1", "trip", ["image"])

            conn.execute(
                """
                UPDATE asset_folders
                SET format_counts_json=NULL,
                    camera_make_counts_json=NULL,
                    camera_model_counts_json=NULL,
                    lens_model_counts_json=NULL,
                    shot_year_counts_json=NULL,
                    shot_month_counts_json=NULL,
                    shot_day_counts_json=NULL
                WHERE root_id='root-1' AND folder_path='trip'
                """
            )
            live_facets = metadata_facets(
                conn,
                root_id="root-1",
                folder_path="trip",
                media_types=["image"],
            )

        tuples = {(row["facet_type"], row["facet_value"], int(row["count"])) for row in facet_rows}
        self.assertIn(("camera_make", "Canon", 1), tuples)
        self.assertIn(("file_format", "jpg", 1), tuples)
        self.assertIn(("shot_year", "2024", 1), tuples)
        self.assertEqual([{"value": "Canon", "count": 1}], table_facets["camera_makes"])
        self.assertEqual([{"value": "jpg", "count": 1}], table_facets["file_formats"])
        self.assertEqual(table_facets, json_facets)
        self.assertEqual(table_facets["camera_makes"], live_facets["camera_makes"])
        self.assertEqual(table_facets["file_formats"], live_facets["file_formats"])


@contextmanager
def _temporary_connection():
    with tempfile.TemporaryDirectory() as tmp:
        conn = connect_database(Path(tmp) / "archive.db")
        try:
            yield conn
        finally:
            conn.close()


def _sqlite_names(conn, object_type: str) -> set[str]:
    return {
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type=?",
            (object_type,),
        ).fetchall()
    }


def _unique_index_columns(conn) -> set[tuple[str, ...]]:
    result: set[tuple[str, ...]] = set()
    for row in conn.execute("PRAGMA index_list(assets)").fetchall():
        if not int(row["unique"]):
            continue
        columns = tuple(column["name"] for column in conn.execute(f"PRAGMA index_info({row['name']})").fetchall())
        result.add(columns)
    return result


def _insert_root(conn) -> None:
    conn.execute(
        """
        INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path, status)
        VALUES ('root-1', 'Root', 'C:/library', 'C:/library/.archivesystem', 'active')
        """
    )


def _seed_assets(conn) -> None:
    _insert_root(conn)
    assets = [
        ("asset-1", "trip/a.jpg", "jpg", "image", "Canon", "R5", "RF 50", "2024-03-02T10:00:00"),
        ("asset-2", "trip/b.mov", "mov", "video", "Sony", "FX3", "GM 24", "2023-12-01T09:00:00"),
    ]
    for asset_id, relative_path, file_format, media_type, make, model, lens, shot_at in assets:
        dates = materialized_shot_date_fields(shot_at)
        conn.execute(
            """
            INSERT INTO assets(
              asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
              file_format, media_type, camera_make, camera_model, lens_model, shot_at,
              shot_date, shot_year, shot_month, shot_day, scan_status, content_signature
            )
            VALUES (?, 'root-1', ?, ?, 100, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'indexed', ?)
            """,
            (
                asset_id,
                relative_path,
                f"hash-{asset_id}",
                file_format,
                media_type,
                make,
                model,
                lens,
                shot_at,
                dates["shot_date"],
                dates["shot_year"],
                dates["shot_month"],
                dates["shot_day"],
                f"sig-{asset_id}",
            ),
        )
    conn.commit()


if __name__ == "__main__":
    unittest.main()
