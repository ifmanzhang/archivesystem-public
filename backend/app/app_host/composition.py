from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass, field
import logging
import sqlite3
import threading
import time
from typing import Any, cast

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from ..api_domain_services import (
    AssetApiService,
    CatalogApiService,
    DiagnosticsApiService,
    ImageClusterApiService,
    SearchApiService,
    StorageApiService,
)
from ..api_models import ShutdownPrepareResponse, StatusResponse, UnlockResponse
from ..core.config import Settings, load_settings
from ..domains.copy_verify.copy_job_service import CopyJobService
from ..domains.import_preflight.import_preflight_service import ImportPreflightService
from ..domains.jobs.job_service import JobService
from ..domains.roots.root_service import RootService
from ..domains.video.video_workflow_service import VideoWorkflowService
from ..import_service import ImportService
from ..infrastructure.openclip.status import compute_status
from ..infrastructure.vector_store import InMemoryVectorStore, QdrantVectorStore
from ..maintenance_service import MaintenanceService
from ..routes.adjustment_presets import create_adjustment_presets_router
from ..routes.archive_packages import create_archive_packages_router
from ..routes.assets import create_assets_router
from ..routes.catalog import create_catalog_router
from ..routes.copy_verify import create_copy_verify_router
from ..routes.diagnostics import create_diagnostics_router
from ..routes.image_clusters import create_image_clusters_router
from ..routes.import_preflight import create_import_preflight_router
from ..routes.jobs import create_jobs_router
from ..routes.roots import create_roots_router
from ..routes.saved_views import create_saved_views_router
from ..routes.search import create_search_router
from ..routes.storage import create_storage_router
from ..routes.video import create_video_router
from ..service import ArchiveService
from .background_tasks import BackgroundTaskRegistry, BackgroundTaskShutdownReport
from .error_handlers import install_exception_handlers
from .http_security import APP_CSP, apply_http_security_headers
from .lifecycle import shutdown_service, start_desktop_watchdog, start_openclip_preload
from .openapi_ids import create_operation_id_generator
from .request_drain import RequestDrainMiddleware
from .static_frontend import FRONTEND_NO_CACHE_HEADERS, NoCacheStaticFiles


LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class AppShutdownReport:
    background_tasks: BackgroundTaskShutdownReport
    resources_closed: bool
    cleanup_deferred: bool
    task_wait_timed_out: bool


@dataclass
class AppContainer:
    """Typed process resources and dependency providers owned by one app."""

    settings: Settings
    service: ArchiveService
    background_tasks: BackgroundTaskRegistry = field(default_factory=BackgroundTaskRegistry)
    task_shutdown_timeout_seconds: float = 5.0
    _state_lock: threading.RLock = field(default_factory=threading.RLock, init=False, repr=False)
    _shutdown_lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _resource_lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _resources_closed: threading.Event = field(default_factory=threading.Event, init=False, repr=False)
    _started: bool = field(default=False, init=False, repr=False)
    _task_wait_timed_out: bool = field(default=False, init=False, repr=False)
    _deferred_cleanup_thread: threading.Thread | None = field(default=None, init=False, repr=False)
    _last_shutdown_report: AppShutdownReport | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        if self.task_shutdown_timeout_seconds < 0:
            raise ValueError("task_shutdown_timeout_seconds must be non-negative")
        if self.service.settings != self.settings:
            raise ValueError("service settings must match container settings")
        self.service.configure_background_tasks(self.background_tasks.run)

    @classmethod
    def build(
        cls,
        *,
        settings: Settings | None = None,
        service: ArchiveService | None = None,
        vector_store: InMemoryVectorStore | QdrantVectorStore | None = None,
        background_tasks: BackgroundTaskRegistry | None = None,
        task_shutdown_timeout_seconds: float = 5.0,
    ) -> AppContainer:
        resolved_settings = settings or (service.settings if service is not None else load_settings())
        if service is not None and service.settings != resolved_settings:
            raise ValueError("injected service and settings do not match")
        if service is not None and vector_store is not None and service.vector_store is not vector_store:
            raise ValueError("vector_store cannot replace the store of an injected service")
        resolved_background_tasks = background_tasks or BackgroundTaskRegistry()
        resolved_service = service or ArchiveService(
            resolved_settings,
            vector_store,
            run_background=resolved_background_tasks.run,
        )
        return cls(
            settings=resolved_settings,
            service=resolved_service,
            background_tasks=resolved_background_tasks,
            task_shutdown_timeout_seconds=task_shutdown_timeout_seconds,
        )

    @property
    def resources_closed(self) -> bool:
        return self._resources_closed.is_set()

    @property
    def last_shutdown_report(self) -> AppShutdownReport | None:
        with self._state_lock:
            return self._last_shutdown_report

    def wait_for_resources_closed(self, timeout_seconds: float | None = None) -> bool:
        return self._resources_closed.wait(timeout=timeout_seconds)

    def start(self) -> None:
        with self._state_lock:
            if not self.background_tasks.accepting or not self.background_tasks.accepting_requests or self.resources_closed:
                raise RuntimeError("application container cannot be restarted after shutdown")
            if self._started:
                return
            self._started = True

        start_desktop_watchdog(self.settings)
        start_openclip_preload(self.settings, self.service, self.background_tasks.run)

    def shutdown(self, *, timeout_seconds: float | None = None) -> AppShutdownReport:
        """Stop tasks before preview cleanup, database close, and model release.

        If a task exceeds the bounded wait, cleanup is deferred until all tasks
        finish. This keeps the database alive for work that cannot be cancelled.
        """
        wait_seconds = self.task_shutdown_timeout_seconds if timeout_seconds is None else timeout_seconds
        if wait_seconds < 0:
            raise ValueError("timeout_seconds must be non-negative")
        deadline = time.monotonic() + wait_seconds
        with self._shutdown_lock:
            self.background_tasks.stop_accepting_requests()
            self.service.signal_background_shutdown()
            request_report = self.background_tasks.wait_for_requests(wait_seconds)
            if request_report.timed_out:
                task_report = request_report
            else:
                self.background_tasks.stop_accepting()
                remaining = max(0.0, deadline - time.monotonic())
                task_report = self.background_tasks.close(remaining)
            if task_report.timed_out:
                self._task_wait_timed_out = True
                LOGGER.warning(
                    "application shutdown timed out with %d active work item(s); resource cleanup deferred",
                    len(task_report.active_tasks),
                )
            else:
                self._close_resources_once()

            report = AppShutdownReport(
                background_tasks=task_report,
                resources_closed=self.resources_closed,
                cleanup_deferred=not self.resources_closed,
                task_wait_timed_out=self._task_wait_timed_out,
            )
            with self._state_lock:
                self._last_shutdown_report = report
            if task_report.timed_out:
                self._ensure_deferred_cleanup()
            return report

    def require_unlocked(self) -> ArchiveService:
        if not self.service.unlocked:
            raise HTTPException(status_code=423, detail="本地编目库尚未打开")
        return self.service

    def require_root_service(self) -> RootService:
        return self.require_unlocked().root_service()

    def require_asset_api_service(self) -> AssetApiService:
        return self.require_unlocked().asset_api_service()

    def require_catalog_api_service(self) -> CatalogApiService:
        return self.require_unlocked().catalog_api_service()

    def require_search_api_service(self) -> SearchApiService:
        return self.require_unlocked().search_api_service()

    def require_image_cluster_api_service(self) -> ImageClusterApiService:
        return self.require_unlocked().image_cluster_api_service()

    def require_storage_api_service(self) -> StorageApiService:
        return self.require_unlocked().storage_api_service()

    def require_diagnostics_api_service(self) -> DiagnosticsApiService:
        return self.require_unlocked().diagnostics_api_service()

    def require_import_service(self) -> ImportService:
        return self.require_unlocked().import_service()

    def require_import_preflight_service(self) -> ImportPreflightService:
        return self.require_unlocked().import_preflight_service()

    def require_saved_views_conn(self) -> sqlite3.Connection:
        return self.require_unlocked().require_conn()

    def require_job_service(self) -> JobService:
        return self.require_unlocked().job_service()

    def require_copy_job_service(self) -> CopyJobService:
        return self.require_unlocked().copy_job_service()

    def require_video_workflow_service(self) -> VideoWorkflowService:
        return self.require_unlocked().video_workflow_service()

    def require_maintenance_service(self) -> MaintenanceService:
        return self.require_unlocked().maintenance_service()

    def _ensure_deferred_cleanup(self) -> None:
        with self._state_lock:
            if self._deferred_cleanup_thread is not None:
                return
            thread = threading.Thread(
                target=self._finish_deferred_cleanup,
                name="archivesystem-deferred-shutdown",
                daemon=True,
            )
            self._deferred_cleanup_thread = thread
            thread.start()

    def _finish_deferred_cleanup(self) -> None:
        self.background_tasks.wait_for_requests(None)
        self.background_tasks.stop_accepting()
        task_report = self.background_tasks.close(None)
        self._close_resources_once()
        with self._state_lock:
            self._last_shutdown_report = AppShutdownReport(
                background_tasks=task_report,
                resources_closed=self.resources_closed,
                cleanup_deferred=False,
                task_wait_timed_out=self._task_wait_timed_out,
            )

    def _close_resources_once(self) -> None:
        if self.resources_closed:
            return
        with self._resource_lock:
            if self.resources_closed:
                return
            shutdown_service(self.service)
            self._resources_closed.set()


class UnlockRequest(BaseModel):
    passphrase: str | None = None


def create_app(
    *,
    container: AppContainer | None = None,
    settings: Settings | None = None,
    service: ArchiveService | None = None,
    vector_store: InMemoryVectorStore | QdrantVectorStore | None = None,
    background_tasks: BackgroundTaskRegistry | None = None,
    task_shutdown_timeout_seconds: float | None = None,
) -> FastAPI:
    if container is not None and any(
        value is not None
        for value in (
            settings,
            service,
            vector_store,
            background_tasks,
            task_shutdown_timeout_seconds,
        )
    ):
        raise ValueError("container cannot be combined with individual dependency overrides")
    app_container = container or AppContainer.build(
        settings=settings,
        service=service,
        vector_store=vector_store,
        background_tasks=background_tasks,
        task_shutdown_timeout_seconds=(5.0 if task_shutdown_timeout_seconds is None else task_shutdown_timeout_seconds),
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            app_container.start()
            yield
        finally:
            app_container.shutdown()

    app = FastAPI(
        title="ArchiveSystem 本地 API",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
        generate_unique_id_function=create_operation_id_generator(),
    )
    app.state.container = app_container
    install_exception_handlers(app)
    _install_middleware(app, app_container.background_tasks)
    _install_api_routes(app, app_container)
    _install_frontend_routes(app, app_container.settings)
    return app


def get_app_container(app: FastAPI) -> AppContainer:
    return cast(AppContainer, app.state.container)


def _install_middleware(app: FastAPI, background_tasks: BackgroundTaskRegistry) -> None:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:8000",
            "http://localhost:8000",
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "tauri://localhost",
        ],
        allow_origin_regex=r"^http://(127\.0\.0\.1|localhost):51[0-9]{2}$",
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )
    app.add_middleware(
        RequestDrainMiddleware,
        registry=background_tasks,
        excluded_paths={"/api/shutdown/prepare"},
    )

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        apply_http_security_headers(response.headers)
        return response


def _install_api_routes(app: FastAPI, container: AppContainer) -> None:
    run_background = container.background_tasks.run
    app.include_router(create_storage_router(container.require_storage_api_service))
    app.include_router(create_archive_packages_router(container.require_storage_api_service))
    app.include_router(create_diagnostics_router(container.require_diagnostics_api_service))
    app.include_router(create_catalog_router(container.require_catalog_api_service))
    app.include_router(create_search_router(container.require_search_api_service))
    app.include_router(create_image_clusters_router(container.require_image_cluster_api_service, run_background))
    app.include_router(create_roots_router(container.require_unlocked, container.require_root_service))
    app.include_router(
        create_import_preflight_router(
            container.require_import_preflight_service,
            container.require_job_service,
            container.require_import_service,
            run_background,
        )
    )
    app.include_router(
        create_copy_verify_router(
            container.require_copy_job_service,
            lambda: container.background_tasks.accepting_requests,
        )
    )
    app.include_router(
        create_jobs_router(
            container.require_job_service,
            container.require_import_service,
            container.require_video_workflow_service,
            container.require_maintenance_service,
            run_background,
            container.require_copy_job_service,
            lambda: container.background_tasks.accepting_requests,
        )
    )
    app.include_router(create_video_router(container.require_video_workflow_service))
    app.include_router(create_saved_views_router(container.require_saved_views_conn, lock=container.service._lock))
    app.include_router(create_adjustment_presets_router(container.require_unlocked))
    app.include_router(create_assets_router(container.require_asset_api_service))

    @app.get("/api/status", response_model=StatusResponse)
    def api_status() -> dict[str, Any]:
        settings = container.settings
        return {
            "unlocked": container.service.unlocked,
            "encrypted": False,
            "qdrant_collection": settings.qdrant_collection,
            "model_id": settings.model_id,
            "embedding_backend": settings.embedding_backend,
            "openclip_worker_process": settings.openclip_worker_process,
            "embedding_dim": settings.embedding_dim,
            "bind_host": settings.bind_host,
            "compute": compute_status(),
        }

    @app.post("/api/shutdown/prepare", response_model=ShutdownPrepareResponse)
    def api_shutdown_prepare() -> dict[str, Any]:
        container.shutdown()
        return {"ok": True}

    @app.get("/api/docs", response_class=HTMLResponse)
    def api_docs() -> str:
        return """
        <!doctype html>
        <html lang="zh-CN">
          <head>
            <meta charset="utf-8" />
            <meta name="viewport" content="width=device-width, initial-scale=1" />
            <title>ArchiveSystem 本地 API</title>
          </head>
          <body>
            <main>
              <h1>ArchiveSystem 本地 API</h1>
              <p>这是 Web UI 使用的本机后端 API。</p>
              <p>机器可读的 OpenAPI 文档位于 <a href="/api/openapi.json">/api/openapi.json</a>。</p>
              <h2>常用端点</h2>
              <ul>
                <li><code>GET /api/status</code> 查看服务状态</li>
                <li><code>POST /api/unlock</code> 打开或初始化本地编目库</li>
                <li><code>GET/POST /api/roots</code> 管理 Windows 素材根目录</li>
                <li><code>POST /api/scans</code> 启动扫描任务</li>
                <li><code>GET /api/assets</code> 列出素材</li>
                <li><code>POST /api/search/text</code> 本地向量文本搜索</li>
                <li><code>POST /api/search/similar</code> 相似素材搜索</li>
              </ul>
              <p>系统没有 embedding 导出 API，也没有原始向量读取 API。</p>
            </main>
          </body>
        </html>
        """

    @app.post("/api/unlock", response_model=UnlockResponse)
    def api_unlock(payload: UnlockRequest) -> dict[str, Any]:
        return container.service.unlock(payload.passphrase)


def _install_frontend_routes(app: FastAPI, settings: Settings) -> None:
    if (settings.frontend_dist / "assets").exists():
        app.mount(
            "/assets",
            NoCacheStaticFiles(directory=settings.frontend_dist / "assets"),
            name="frontend-assets",
        )

    @app.get("/", include_in_schema=False)
    def frontend_root():
        index = settings.frontend_dist / "index.html"
        if not index.exists():
            return HTMLResponse(
                "<h1>ArchiveSystem UI 尚未构建</h1><p>请运行 npm --prefix frontend run build。</p>",
                status_code=503,
                headers=FRONTEND_NO_CACHE_HEADERS,
            )
        return FileResponse(index, headers=FRONTEND_NO_CACHE_HEADERS)

    @app.get("/{full_path:path}", include_in_schema=False)
    def frontend_fallback(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="未找到")
        return frontend_root()


__all__ = [
    "APP_CSP",
    "AppContainer",
    "AppShutdownReport",
    "create_app",
    "get_app_container",
]
