# Backend Package Migration

P36 starts a gradual migration from flat `backend/app/*.py` modules to packages
that express business and infrastructure boundaries.

## Target Packages

- `backend.app.core`: cross-domain primitives such as configuration, errors,
  security, identifiers, database connection entry points, and path helpers.
- `backend.app.domains`: business domains such as assets, roots, jobs,
  scanner, thumbnails, embeddings, video, copy verification, storage, and
  relink.
- `backend.app.infrastructure`: adapters for SQLite, Qdrant, FFmpeg, ExifTool,
  OpenCLIP, and other external tools.
- `backend.app.maintenance`: consistency, cleanup, and long-running
  maintenance workflows that span domains.

## Migration Rules

- Existing imports for migrated modules have been retired in favor of package
  imports.
- Existing application entrypoints such as `backend.app.service` remain
  importable. Migrated implementation modules should be imported through
  package paths such as `backend.app.domains.video`,
  `backend.app.domains.scanner`, `backend.app.infrastructure.sqlite`, and
  `backend.app.core`.
- New domain modules should be added under `backend/app/domains/<domain>/`
  instead of adding more flat domain files directly under `backend/app`.
- Root compatibility facades in `backend/app/*.py` were temporary migration
  exceptions. After P55 no root compatibility facades remain.
- Do not change HTTP API paths, response wire shapes, frontend API exports,
  Tauri command names, or desktop startup/shutdown behavior as part of package
  migration.
- Do not read or move real data directories such as `archive_data/`,
  `local_roots/`, `models/`, or `snapshots/`.
- New root modules must be intentional entrypoints, composition services,
  API bridges, or documented migration bridges.

## P43 Root Budget

After P40-P42, `backend/app` root is a compatibility and composition layer.
New implementation files must be placed in one of these package families:

- `backend/app/core/` for cross-domain primitives.
- `backend/app/domains/<domain>/` for business-domain implementation.
- `backend/app/infrastructure/` for external adapters and storage backends.
- `backend/app/maintenance/` for cross-domain maintenance workflows.

The root may keep these non-facade modules because they are application
entrypoints, API models, or cross-domain composition services:

```text
__init__.py
api_domain_services.py
api_models.py
consistency_service.py
cuda_video_proxy.py
embedding_repository.py
gpu_lut.py
image_support.py
import_service.py
main.py
maintenance_service.py
media_types.py
preview_service.py
service.py
service_facade_assets.py
service_facade_jobs.py
service_facade_roots.py
service_facade_storage.py
service_facade_video.py
service_registry.py
startup_maintenance_service.py
workflow_context.py
```

Root compatibility facades were allowed only while call sites moved to package
paths. They contained import/re-export glue, contract marker comments, and no
new SQL, router declarations, or business workflow implementation. After P55,
the final root facade was removed and the `ArchiveService` mixin composition
lives directly in `service.py`.
No root compatibility facades remain after P55.

The remaining `service_facade_*` files are not compatibility facades; they are
domain-specific forwarding mixins for the `ArchiveService` composition layer.
They should stay thin and should not accumulate SQL, router declarations, or
business workflow rules.

Removed root compatibility facade groups after P55:

- Core and infrastructure: `config.py`, `errors.py`, `security.py`, `ids.py`,
  `path_utils.py`, `system_utils.py`, `database.py`, `database_schema.py`,
  `database_migrations.py`, and `vector_store.py`.
- Jobs: `jobs.py` and `job_lifecycle.py`.
- Scanner/video: `scanner.py`, `video.py`, and `video_dtos.py`.
- Lower-risk domain and infrastructure helper facades were removed in P52-P53.

Package-only migrated modules now include core helpers, SQLite adapters,
vector stores, jobs, scanner, video, assets/search/catalog, roots, copy verify,
storage, relink, OpenCLIP helpers, cross-domain coverage/metadata/derivative
helpers, scanner helper modules, and video subdomain helper modules.

New root files outside these lists should fail architecture review unless the
allowlist is intentionally updated with a short reason.

## P47 Database Governance Rules

SQLite schema and migration implementation belongs under
`backend/app/infrastructure/sqlite/`.

- `schema.py` is the aggregate entry point and should only compose schema
  fragments from `schema_core.py`, `schema_assets.py`,
  `schema_job_runtime.py`, `schema_storage.py`, `schema_video.py`, and
  `schema_relink.py`. `schema_jobs.py` contains the legacy scan-job schema and
  is imported only by numbered migration and explicit offline rollback code;
  it must not re-enter the production aggregate.
- `migrations.py` is the aggregate migration entry point. Legacy idempotent
  repairs belong in `migrations_legacy.py`; new migrations must be numbered
  and registered through `NumberedMigration` so they are recorded in
  `schema_migrations`.
- New migration names use a five digit version prefix and a descriptive snake
  case name, for example `45001_asset_shot_date_columns`.
- SQLite callers should import from `backend.app.infrastructure.sqlite.*`.
- Core helpers should import from `backend.app.core.*`; vector store callers
  should import from `backend.app.infrastructure.vector_store`.

Asset shot date materialization is an internal query optimization:

- `shot_at` remains the source field exposed through API responses.
- `shot_date`, `shot_year`, `shot_month`, and `shot_day` are internal SQLite
  columns maintained by scanner metadata writes, metadata backfill, and SQLite
  insert/update triggers.
- Asset list filters and metadata facets should use the materialized columns
  instead of high-frequency `substr(shot_at, ...)` expressions.

Job history retention is centralized in
`backend/app/domains/storage/job_history_retention.py` through
`JobHistoryRetentionPolicy`:

- Default policy keeps recent terminal canonical job details, retains
  failed/cancelled jobs longer, and never compacts active/running/pausing or
  cancelling jobs.
- `compact_job_history` is the shared entry point for explicit storage
  maintenance. It compacts canonical `job_items` and `job_events` while
  preserving `jobs` main rows and the existing storage maintenance response
  keys. Startup maintenance only runs
  lightweight SQLite optimization so opening the library cannot block the UI
  behind a large historical job compaction.

Remaining documented root exceptions:

- Domain and infrastructure implementation modules should prefer package paths
  directly. `service.py` may compose service facade mixins because it owns the
  `ArchiveService` entrypoint.

## P51 Maintenance Governance Closure

Root compatibility facades were removed after their internal call sites moved to
package paths. Internal implementation modules should import from
`backend.app.domains.*`, `backend.app.infrastructure.*`, or
`backend.app.maintenance.*`.

Cross-domain ownership after P49:

- `backend.app.maintenance.coverage` owns coverage snapshot and coverage query
  implementation.
- `backend.app.domains.roots.folder_stats` owns folder tree statistics,
  folder facet cache reads, and folder facet cache writes.
- `backend.app.infrastructure.exiftool.metadata` owns ExifTool/Pillow metadata
  extraction.
- `backend.app.domains.thumbnails.derivatives` owns thumbnail and preview
  derivative byte generation.

SQLite schema/index placement after P50:

- `schema_*.py` fragments define tables only.
- `migrations_*.py` modules own index creation and numbered compatible
  migrations.
- `migrations.py` is the aggregate entry point and registers numbered
  migrations, including `50001_folder_facets_cache`.

Folder facet cache rules:

- Root folder rebuild writes `folder_facets` and keeps
  `asset_folders.*_counts_json` as a compatibility cache.
- Metadata facet reads use this order: folder_facets -> JSON cache -> live
  SQL query.
- `folder_facets` is internal infrastructure; it is not exposed through HTTP or
  frontend response shapes.

Current state after P55:

- Backend root remains a composition layer at 22 Python files.
- Root facade pruning now leaves 0 compatibility facades and 22
  entrypoint/composition/API bridge files.
- Assets/search/catalog, roots, copy verify, storage, relink, OpenCLIP helpers,
  cross-domain coverage/metadata/derivative helpers, scanner helper modules,
  and video subdomain helper modules are package-only.
- Internal DTOs are canonical under `backend/app/dtos/`; the old root
  `domain_dtos.py` aggregate has been removed.
- Ordinary tests and shared fixtures should import implementations through
  canonical package paths. Scanner/video monkeypatch paths should target
  `backend.app.domains.*` modules.
- Database governance score is about 8.7/10; overall maintainability is about
  8.5/10.
- Remaining exceptions are the intentional application entrypoints,
  composition services, and API bridges.

Domain package import convention after P57:

- New code should import canonical implementation modules such as
  `asset_service.py`, `job_service.py`, and `video_workflow_service.py`.
- Short alias modules such as `service.py`, `repository.py`, `workflow.py`, or
  `processing.py` have been retired. Reintroducing one needs an explicit
  compatibility owner and a removal plan.
