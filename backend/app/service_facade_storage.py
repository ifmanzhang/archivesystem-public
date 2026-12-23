from __future__ import annotations

from .dtos.storage import (
    CompactJobHistoryResult,
    LegacyVideoProxyCleanupResult,
    StorageCleanupExecuteResult,
    StorageCleanupPlanDto,
    StorageHealthDto,
    StorageMaintenanceResult,
    StorageReconcileDto,
    StorageSummaryDto,
    VerifyEmbeddingStatusResult,
)


class ArchiveServiceStorageFacadeMixin:
    def verify_embedding_status(
        self,
        *,
        root_id: str | None = None,
        folder_path: str | None = None,
        limit: int | None = None,
    ) -> VerifyEmbeddingStatusResult:
        with self._lock:
            return self._maintenance_service().verify_embedding_status(root_id=root_id, folder_path=folder_path, limit=limit)

    def storage_health(self, root_id: str | None = None, folder_path: str | None = None) -> StorageHealthDto:
        return self._storage_api_service().storage_health(root_id=root_id, folder_path=folder_path)

    def storage_reconcile(self, *, verify_vectors: bool = False, limit: int = 10000) -> StorageReconcileDto:
        return self._storage_api_service().storage_reconcile(verify_vectors=verify_vectors, limit=limit)

    def compact_job_history(self, *, keep_recent_jobs: int = 30, prune_terminal_pending: bool = True) -> CompactJobHistoryResult:
        return self._maintenance_service().compact_job_history(
            keep_recent_jobs=keep_recent_jobs,
            prune_terminal_pending=prune_terminal_pending,
        )

    def run_storage_maintenance(self, **kwargs) -> StorageMaintenanceResult:
        return self._maintenance_service().run_storage_maintenance(**kwargs)

    def cleanup_legacy_video_proxies(self) -> LegacyVideoProxyCleanupResult:
        return self._maintenance_service().cleanup_legacy_video_proxies()

    def storage_summary(self, root_id: str | None = None, folder_path: str | None = None) -> StorageSummaryDto:
        return self._storage_api_service().storage_summary(root_id=root_id, folder_path=folder_path)

    def create_cleanup_plan(self, *, root_id: str | None, folder_path: str | None, types: list[str]) -> StorageCleanupPlanDto:
        return self._storage_api_service().create_cleanup_plan(root_id=root_id, folder_path=folder_path, types=types)

    def execute_cleanup_plan(self, plan_id: str, plan_hash: str) -> StorageCleanupExecuteResult:
        return self._storage_api_service().execute_cleanup_plan(plan_id, plan_hash)

    def create_archive_package_plan(self) -> dict:
        return self._storage_api_service().create_archive_package_plan()

    def execute_archive_package_plan(self, plan_id: str, plan_hash: str) -> dict:
        return self._storage_api_service().execute_archive_package_plan(plan_id, plan_hash)

    def archive_package_restore_preflight(self, package_path: str) -> dict:
        return self._storage_api_service().archive_package_restore_preflight(package_path)
