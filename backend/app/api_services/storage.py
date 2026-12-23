from __future__ import annotations

import threading
from typing import Any, Callable

from backend.app.core.config import Settings
from ..domains.storage.archive_packages import (
    archive_package_restore_preflight,
    create_archive_package_plan,
    execute_archive_package_plan,
)
from ..domains.storage.storage_cleanup import create_cleanup_plan as storage_cleanup_create_plan
from ..domains.storage.storage_cleanup import execute_cleanup_plan as storage_cleanup_execute_plan
from ..domains.storage.storage_health import storage_health as storage_health_report
from ..domains.storage.storage_health import storage_reconcile as storage_reconcile_report
from ..domains.storage.storage_health import storage_summary as storage_summary_report
from ..dtos.storage import (
    ArchivePackagePlanDto,
    ArchivePackageRestorePreflightDto,
    StorageCleanupExecuteResult,
    StorageCleanupPlanDto,
    StorageHealthDto,
    StorageMaintenanceResult,
    StorageReconcileDto,
    StorageSummaryDto,
)


class StorageApiService:
    def __init__(
        self,
        *,
        settings: Settings,
        lock: threading.RLock,
        require_conn: Callable[[], Any],
        vector_store: Any,
        embedder: Any,
        ensure_no_active_jobs: Callable[..., None],
        maintenance_service: Callable[[], Any],
    ) -> None:
        self.settings = settings
        self._lock = lock
        self.require_conn = require_conn
        self.vector_store = vector_store
        self.embedder = embedder
        self.ensure_no_active_jobs = ensure_no_active_jobs
        self.maintenance_service = maintenance_service

    def storage_summary(self, root_id: str | None = None, folder_path: str | None = None) -> StorageSummaryDto:
        return storage_summary_report(self.require_conn(), root_id=root_id, folder_path=folder_path)

    def storage_health(self, root_id: str | None = None, folder_path: str | None = None) -> StorageHealthDto:
        return storage_health_report(
            self.settings,
            self.require_conn(),
            model_id=self.embedder.model_id,
            qdrant_collection=self.settings.qdrant_collection,
            root_id=root_id,
            folder_path=folder_path,
        )

    def storage_reconcile(self, *, verify_vectors: bool = False, limit: int = 10000) -> StorageReconcileDto:
        return storage_reconcile_report(
            self.require_conn(),
            self.vector_store,
            qdrant_collection=self.settings.qdrant_collection,
            verify_vectors=verify_vectors,
            limit=limit,
        )

    def create_cleanup_plan(self, *, root_id: str | None, folder_path: str | None, types: list[str]) -> StorageCleanupPlanDto:
        with self._lock:
            return storage_cleanup_create_plan(
                conn=self.require_conn(),
                root_id=root_id,
                folder_path=folder_path,
                types=types,
                ensure_no_active_jobs=self.ensure_no_active_jobs,
            )

    def execute_cleanup_plan(self, plan_id: str, plan_hash: str) -> StorageCleanupExecuteResult:
        with self._lock:
            return storage_cleanup_execute_plan(
                settings=self.settings,
                vector_store=self.vector_store,
                conn=self.require_conn(),
                plan_id=plan_id,
                plan_hash=plan_hash,
                ensure_no_active_jobs=self.ensure_no_active_jobs,
            )

    def run_storage_maintenance(
        self,
        *,
        keep_recent_jobs: int = 30,
        checkpoint: bool = True,
        vacuum: bool = False,
        cleanup_temp_video_proxies: bool = True,
        cleanup_legacy_video_proxies: bool = True,
    ) -> StorageMaintenanceResult:
        with self._lock:
            return self.maintenance_service().run_storage_maintenance(
                keep_recent_jobs=keep_recent_jobs,
                checkpoint=checkpoint,
                vacuum=vacuum,
                cleanup_temp_video_proxies=cleanup_temp_video_proxies,
                cleanup_legacy_video_proxies=cleanup_legacy_video_proxies,
            )

    def create_archive_package_plan(self) -> ArchivePackagePlanDto:
        with self._lock:
            return create_archive_package_plan(
                settings=self.settings,
                conn=self.require_conn(),
                vector_store=self.vector_store,
            )

    def execute_archive_package_plan(self, plan_id: str, plan_hash: str) -> ArchivePackagePlanDto:
        with self._lock:
            return execute_archive_package_plan(
                settings=self.settings,
                conn=self.require_conn(),
                vector_store=self.vector_store,
                plan_id=plan_id,
                plan_hash=plan_hash,
            )

    def archive_package_restore_preflight(self, package_path: str) -> ArchivePackageRestorePreflightDto:
        return archive_package_restore_preflight(settings=self.settings, package_path=package_path)
