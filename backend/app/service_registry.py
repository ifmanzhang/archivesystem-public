from __future__ import annotations

from typing import Any

from .api_domain_services import (
    AssetApiService,
    CatalogApiService,
    DiagnosticsApiService,
    ImageClusterApiService,
    SearchApiService,
    StorageApiService,
)
from .domains.assets.asset_service import AssetService
from .domains.copy_verify.copy_job_service import CopyJobService
from .domains.import_preflight.import_preflight_service import ImportPreflightService
from .import_service import ImportService
from .domains.jobs.job_service import JobService
from .maintenance_service import MaintenanceService
from .domains.roots.root_service import RootService
from .domains.video.video_workflow_service import VideoWorkflowService


class ArchiveServiceRegistry:
    """Creates per-call domain services while keeping wiring out of ArchiveService."""

    def __init__(self, owner: Any) -> None:
        self.owner = owner

    def root(self) -> RootService:
        owner = self.owner
        return RootService(
            settings=owner.settings,
            lock=owner._lock,
            require_conn=owner.require_conn,
            vector_store=owner.vector_store,
            root_tree_cache=owner._root_tree_cache,
            root_tree_media_cache=owner._root_tree_media_cache,
        )

    def import_flow(self) -> ImportService:
        owner = self.owner
        image_embedder = owner.create_image_embedder()
        return ImportService(
            settings=owner.settings,
            lock=owner._lock,
            require_conn=owner.require_conn,
            vector_store=owner.vector_store,
            embedder=image_embedder,
            release_embedder=getattr(image_embedder, "release", owner.release_embedder),
            delete_invalid_thumbnail_artifacts=owner._delete_invalid_thumbnail_artifacts,
        )

    def import_preflight(self) -> ImportPreflightService:
        owner = self.owner
        return ImportPreflightService(
            settings=owner.settings,
            lock=owner._lock,
            require_conn=owner.require_conn,
        )

    def video(self) -> VideoWorkflowService:
        owner = self.owner
        return VideoWorkflowService(
            settings=owner.settings,
            vector_store=owner.vector_store,
            embedder=owner.embedder,
            release_embedder=owner.release_embedder,
            ensure_no_active_root_jobs=owner._ensure_no_active_root_jobs,
            require_conn=owner.require_conn,
            artifact_path=owner._artifact_path,
            get_asset=owner.get_asset,
        )

    def maintenance(self) -> MaintenanceService:
        owner = self.owner
        return MaintenanceService(
            settings=owner.settings,
            lock=owner._lock,
            require_conn=owner.require_conn,
            vector_store=owner.vector_store,
            embedder=owner.embedder,
            cleanup_temp_video_proxies=owner.cleanup_temp_video_proxies,
        )

    def job(self) -> JobService:
        owner = self.owner
        return JobService(lock=owner._lock, require_conn=owner.require_conn, read_conn=owner._read_conn)

    def copy_job(self) -> CopyJobService:
        owner = self.owner
        return CopyJobService(
            settings=owner.settings,
            lock=owner._lock,
            require_conn=owner.require_conn,
            run_background=owner._run_background,
            active_workers=owner._active_copy_workers,
        )

    def asset_core(self) -> AssetService:
        owner = self.owner
        return AssetService(
            settings=owner.settings,
            lock=owner._lock,
            require_conn=owner.require_conn,
            read_conn=owner._read_conn,
            embedder=owner.embedder,
        )

    def asset_api(self) -> AssetApiService:
        owner = self.owner
        return AssetApiService(
            settings=owner.settings,
            lock=owner._lock,
            require_conn=owner.require_conn,
            read_conn=owner._read_conn,
            asset_service=self.asset_core(),
            embedder=owner.embedder,
        )

    def catalog_api(self) -> CatalogApiService:
        owner = self.owner
        return CatalogApiService(
            settings=owner.settings,
            read_conn=owner._read_conn,
            embedder=owner.embedder,
            thumbnail_artifact_is_readable=owner._thumbnail_artifact_is_readable,
            verify_embedding_status=owner.verify_embedding_status,
        )

    def search_api(self) -> SearchApiService:
        owner = self.owner
        return SearchApiService(
            settings=owner.settings,
            vector_store=owner.vector_store,
            embedder=owner.embedder,
            release_embedder=owner.release_embedder,
            read_conn=owner._read_conn,
            asset_service=self.asset_core(),
        )

    def image_cluster_api(self) -> ImageClusterApiService:
        owner = self.owner
        return ImageClusterApiService(
            settings=owner.settings,
            lock=owner._lock,
            require_conn=owner.require_conn,
            read_conn=owner._read_conn,
            vector_store=owner.vector_store,
            embedder=owner.embedder,
            asset_service=self.asset_core(),
        )

    def storage_api(self) -> StorageApiService:
        owner = self.owner
        return StorageApiService(
            settings=owner.settings,
            lock=owner._lock,
            require_conn=owner.require_conn,
            vector_store=owner.vector_store,
            embedder=owner.embedder,
            ensure_no_active_jobs=owner._ensure_no_active_root_jobs,
            maintenance_service=self.maintenance,
        )

    def diagnostics_api(self) -> DiagnosticsApiService:
        owner = self.owner
        return DiagnosticsApiService(
            settings=owner.settings,
            lock=owner._lock,
            require_conn=owner.require_conn,
            vector_store=owner.vector_store,
            embedder=owner.embedder,
            ensure_no_active_jobs=owner._ensure_no_active_root_jobs,
            maintenance_service=self.maintenance,
        )
