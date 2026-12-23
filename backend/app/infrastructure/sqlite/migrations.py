from __future__ import annotations

from .migration_ledger import (
    NumberedMigration,
    RetiredMigration,
    ensure_migration_ledger,
    run_numbered_migrations,
    validate_retired_migrations,
)
from .migrations_assets import (
    create_asset_indexes,
    drop_duplicate_asset_root_path_indexes,
    migrate_adjustment_presets_table,
    migrate_asset_adjustments_table,
    migrate_asset_shot_date_columns,
    migrate_saved_views_table,
)
from .migrations_jobs import create_job_indexes
from .migrations_job_runtime import create_job_runtime_indexes
from .migrations_job_single_track import backfill_legacy_scan_jobs, retire_legacy_scan_job_tables
from .migrations_legacy import migrate_legacy_schema
from .migrations_relink import create_relink_indexes
from .migrations_retire_copy import drop_legacy_copy_lifecycle_events, drop_legacy_copy_tables
from .migrations_storage import (
    create_storage_indexes,
    migrate_archive_package_plans_table,
    migrate_derived_artifact_export_metadata,
    migrate_folder_facets_cache,
)
from .migrations_video import create_video_indexes

NUMBERED_MIGRATIONS: tuple[NumberedMigration, ...] = (
    NumberedMigration(45001, "asset_shot_date_columns", migrate_asset_shot_date_columns),
    NumberedMigration(50001, "folder_facets_cache", migrate_folder_facets_cache),
    NumberedMigration(52001, "asset_adjustments_table", migrate_asset_adjustments_table),
    NumberedMigration(54001, "saved_views_table", migrate_saved_views_table),
    NumberedMigration(55001, "adjustment_presets_table", migrate_adjustment_presets_table),
    NumberedMigration(56001, "derived_artifact_export_metadata", migrate_derived_artifact_export_metadata),
    NumberedMigration(56002, "drop_duplicate_asset_root_path_indexes", drop_duplicate_asset_root_path_indexes),
    NumberedMigration(57001, "archive_package_plans_table", migrate_archive_package_plans_table),
    NumberedMigration(58001, "drop_legacy_copy_tables", drop_legacy_copy_tables),
    NumberedMigration(58002, "drop_legacy_copy_lifecycle_events", drop_legacy_copy_lifecycle_events),
    NumberedMigration(59001, "backfill_legacy_scan_jobs", backfill_legacy_scan_jobs),
    NumberedMigration(59002, "retire_legacy_scan_job_tables", retire_legacy_scan_job_tables),
)

# These migrations belonged to schemas that have since been physically
# retired. Existing ledger rows still carry useful downgrade/corruption
# evidence, so their stable identities remain validated without replaying or
# adding them to a newly created database.
RETIRED_MIGRATIONS: tuple[RetiredMigration, ...] = (
    RetiredMigration(
        53001,
        "copy_multi_root_columns",
        "app.infrastructure.sqlite.migrations_copy.migrate_copy_multi_root_columns",
    ),
)


def migrate_schema(conn) -> None:
    ensure_migration_ledger(conn)
    validate_retired_migrations(conn, RETIRED_MIGRATIONS)
    migrate_legacy_schema(conn)
    run_numbered_migrations(conn, NUMBERED_MIGRATIONS)


def create_migrated_indexes(conn) -> None:
    create_asset_indexes(conn)
    create_job_runtime_indexes(conn)
    create_storage_indexes(conn)
    create_job_indexes(conn)
    create_relink_indexes(conn)
    create_video_indexes(conn)


__all__ = [
    "NUMBERED_MIGRATIONS",
    "RETIRED_MIGRATIONS",
    "create_migrated_indexes",
    "migrate_schema",
]
