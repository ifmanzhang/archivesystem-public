from __future__ import annotations

from collections.abc import Callable
import logging
import threading
from typing import Any

from .api_domain_services import (
    AssetApiService,
    CatalogApiService,
    DiagnosticsApiService,
    ImageClusterApiService,
    SearchApiService,
    StorageApiService,
)
from .core.config import Settings
from .core.errors import LockedError
from .core.security import ensure_app_derived
from .domains.assets.asset_service import AssetService
from .domains.copy_verify.copy_job_service import CopyJobService
from .domains.import_preflight.import_preflight_service import ImportPreflightService
from .domains.jobs.job_service import JobService, recover_interrupted_jobs
from .domains.roots.root_service import RootService
from .domains.storage.storage_maintenance import migrate_legacy_sidecars as storage_migrate_legacy_sidecars
from .domains.video.video_workflow_service import VideoWorkflowService
from .import_service import ImportService
from .infrastructure.openclip.embedder import create_embedder
from .infrastructure.image_embedding_router import create_image_embedding_router
from .domains.scanner.scanner_embeddings import image_embedding_targets
from .infrastructure.sqlite.database import connect_database, init_schema
from .infrastructure.vector_store import InMemoryVectorStore, QdrantVectorStore
from .maintenance_service import MaintenanceService
from .service_facade_assets import ArchiveServiceAssetsFacadeMixin
from .service_facade_jobs import ArchiveServiceJobsFacadeMixin
from .service_facade_roots import ArchiveServiceRootsFacadeMixin
from .service_facade_storage import ArchiveServiceStorageFacadeMixin
from .service_facade_video import ArchiveServiceVideoFacadeMixin
from .service_registry import ArchiveServiceRegistry
from .startup_maintenance_service import StartupMaintenanceService


LOGGER = logging.getLogger(__name__)


def _run_detached(name: str, func: Callable[[], None]) -> None:
    """Compatibility runner for ArchiveService instances used without an app host."""

    def run() -> None:
        try:
            func()
        except Exception:
            LOGGER.exception("detached service task failed: %s", name)

    threading.Thread(target=run, name=f"archivesystem-{name}", daemon=True).start()


class ArchiveServiceFacadeMixin(
    ArchiveServiceRootsFacadeMixin,
    ArchiveServiceJobsFacadeMixin,
    ArchiveServiceVideoFacadeMixin,
    ArchiveServiceStorageFacadeMixin,
    ArchiveServiceAssetsFacadeMixin,
):
    """Composed domain-specific forwarding mixins for ArchiveService."""


class ArchiveService(ArchiveServiceFacadeMixin):
    def __init__(
        self,
        settings: Settings,
        vector_store: InMemoryVectorStore | QdrantVectorStore | None = None,
        *,
        run_background: Callable[[str, Callable[[], None]], None] | None = None,
    ):
        self.settings = settings
        self._conn = None
        self._closed = False
        self._lock = threading.RLock()
        self._embedder_lock = threading.RLock()
        self._run_background = run_background if run_background is not None else _run_detached
        self._active_copy_workers: set[str] = set()
        self._root_tree_cache: dict[str, tuple[tuple[int, str | None], dict[str, Any]]] = {}
        self._root_tree_media_cache: dict[tuple[str, tuple[str, ...]], tuple[tuple[int, str | None], dict[str, Any]]] = {}
        self.vector_store = vector_store or QdrantVectorStore(settings.qdrant_url)
        self.embedder = create_embedder(settings)
        self.services = ArchiveServiceRegistry(self)
        self._startup_maintenance = StartupMaintenanceService(
            lock=self._lock,
            require_conn=self.require_conn,
            run_background=self._run_background,
        )

    def configure_background_tasks(
        self,
        run_background: Callable[[str, Callable[[], None]], None],
    ) -> None:
        """Attach host-owned task lifecycle before any managed work starts."""
        with self._lock:
            if self._closed:
                raise RuntimeError("ArchiveService is closed")
            if self._run_background == run_background:
                return
            if self._conn is not None:
                raise RuntimeError("cannot replace background task ownership after ArchiveService.unlock()")
            self._run_background = run_background
            self._startup_maintenance.configure_background_runner(run_background)

    def signal_background_shutdown(self) -> None:
        """Cancel delay-only background work before the host waits for workers."""
        self._startup_maintenance.cancel()

    @property
    def unlocked(self) -> bool:
        return self._conn is not None

    def _unlock_status(self) -> dict[str, Any]:
        return {"unlocked": True, "encrypted": False, "collection": self.settings.qdrant_collection}

    def unlock(self, passphrase: str | None = None) -> dict[str, Any]:
        del passphrase
        with self._lock:
            if self._closed:
                raise RuntimeError("ArchiveService is closed")
            if self._conn is not None:
                return self._unlock_status()
            ensure_app_derived(self.settings.app_data)
            self.cleanup_temp_video_proxies()
            conn = connect_database(self.settings.db_path)
            try:
                init_schema(conn)
                self._recover_interrupted_jobs(conn)
                for target in image_embedding_targets(
                    self.create_image_embedder(),
                    qdrant_collection=self.settings.qdrant_collection,
                    vector_dim=self.settings.embedding_dim,
                ):
                    self.vector_store.ensure_collection(target.qdrant_collection, target.vector_dim)
                self._conn = conn
                self._migrate_legacy_sidecars()
                self._schedule_startup_storage_maintenance()
                return self._unlock_status()
            except BaseException as exc:
                if self._conn is conn:
                    self._conn = None
                try:
                    conn.close()
                except Exception as close_exc:
                    exc.add_note(f"failed to close database after unlock error: {close_exc!r}")
                raise

    def require_conn(self):
        if self._conn is None:
            raise LockedError("本地编目库尚未打开")
        return self._conn

    def _read_conn(self):
        if self._conn is None:
            raise LockedError("本地编目库尚未打开")
        return connect_database(self.settings.db_path)

    def _recover_interrupted_jobs(self, conn) -> None:
        recover_interrupted_jobs(conn)

    def _schedule_startup_storage_maintenance(self) -> None:
        self._startup_maintenance.schedule()

    def _run_startup_storage_maintenance(self) -> None:
        self._startup_maintenance.run_once()

    def _migrate_legacy_sidecars(self) -> dict[str, int]:
        return storage_migrate_legacy_sidecars(self.settings, self.require_conn())

    def release_embedder(self) -> None:
        with self._embedder_lock:
            release = getattr(self.embedder, "release", None)
            if callable(release):
                release()

    def close(self) -> None:
        """Release process-owned resources once and make the service unusable."""
        errors: list[Exception] = []
        self.signal_background_shutdown()
        with self._lock:
            if self._closed:
                return
            self._closed = True

            # Detach database state before invoking cleanup so callers
            # immediately observe a locked service even when cleanup fails.
            conn = self._conn
            self._conn = None

            if conn is not None:
                try:
                    conn.close()
                except Exception as exc:
                    errors.append(exc)

            # Active preloads own this lock. Wait for them to finish before
            # detaching and releasing the same model instance.
            with self._embedder_lock:
                embedder = self.embedder
                self.embedder = None

                release = getattr(embedder, "release", None)
                if callable(release):
                    try:
                        release()
                    except Exception as exc:
                        errors.append(exc)

        if errors:
            raise errors[0]

    def shutdown(self) -> None:
        self.close()

    def create_image_embedder(self):
        return create_image_embedding_router(self.settings, self.embedder)

    def preload_embedder(self) -> None:
        with self._embedder_lock:
            if self._closed:
                return
            preload = getattr(self.embedder, "preload", None)
            if callable(preload):
                preload()

    def _root_service(self) -> RootService:
        return self.services.root()

    def _import_service(self) -> ImportService:
        return self.services.import_flow()

    def _import_preflight_service(self) -> ImportPreflightService:
        return self.services.import_preflight()

    def _video_workflow_service(self) -> VideoWorkflowService:
        return self.services.video()

    def _maintenance_service(self) -> MaintenanceService:
        return self.services.maintenance()

    def _job_service(self) -> JobService:
        return self.services.job()

    def _copy_job_service(self) -> CopyJobService:
        return self.services.copy_job()

    def _asset_service(self) -> AssetService:
        return self.services.asset_core()

    def _asset_api_service(self) -> AssetApiService:
        return self.services.asset_api()

    def _catalog_api_service(self) -> CatalogApiService:
        return self.services.catalog_api()

    def _search_api_service(self) -> SearchApiService:
        return self.services.search_api()

    def _image_cluster_api_service(self) -> ImageClusterApiService:
        return self.services.image_cluster_api()

    def _storage_api_service(self) -> StorageApiService:
        return self.services.storage_api()

    def _diagnostics_api_service(self) -> DiagnosticsApiService:
        return self.services.diagnostics_api()

    def asset_api_service(self) -> AssetApiService:
        return self._asset_api_service()

    def catalog_api_service(self) -> CatalogApiService:
        return self._catalog_api_service()

    def search_api_service(self) -> SearchApiService:
        return self._search_api_service()

    def image_cluster_api_service(self) -> ImageClusterApiService:
        return self._image_cluster_api_service()

    def storage_api_service(self) -> StorageApiService:
        return self._storage_api_service()

    def diagnostics_api_service(self) -> DiagnosticsApiService:
        return self._diagnostics_api_service()

    def import_service(self) -> ImportService:
        return self._import_service()

    def import_preflight_service(self) -> ImportPreflightService:
        return self._import_preflight_service()

    def job_service(self) -> JobService:
        return self._job_service()

    def copy_job_service(self) -> CopyJobService:
        return self._copy_job_service()

    def video_workflow_service(self) -> VideoWorkflowService:
        return self._video_workflow_service()

    def maintenance_service(self) -> MaintenanceService:
        return self._maintenance_service()
