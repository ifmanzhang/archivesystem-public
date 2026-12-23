from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import io
import json
import os
from pathlib import Path
import shutil
import threading
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from PIL import Image

from backend.app.app_host.background_tasks import BackgroundTaskRegistry
from backend.app.core.config import Settings
from backend.app.domains.copy_verify.copy_verify import make_hasher
from backend.app.infrastructure.openclip.embedder import DeterministicLocalEmbedder, OpenClipLocalEmbedder, _text_prompts
from backend.app.domains.thumbnails.derivatives import full_preview_from_raw_with_method
from backend.app.infrastructure.exiftool.metadata import normalize_exiftool_record
from backend.app.service import ArchiveService
from backend.app.infrastructure.vector_store import InMemoryVectorStore


SANDBOX_TMP = Path(os.environ.get("ARCHIVE_TEST_TMP", ".test_tmp")).resolve()


@dataclass(frozen=True)
class _TrackedArchiveService:
    service: ArchiveService
    background_tasks: BackgroundTaskRegistry | None = None


_SERVICE_SCOPES: ContextVar[tuple[list[_TrackedArchiveService], ...]] = ContextVar(
    "archive_test_service_scopes",
    default=(),
)


def _require_service_scope() -> list[_TrackedArchiveService]:
    scopes = _SERVICE_SCOPES.get()
    if not scopes:
        raise RuntimeError("ArchiveService tracking requires temporary_directory()")
    return scopes[-1]


def track_archive_service(
    service: ArchiveService,
    background_tasks: BackgroundTaskRegistry | None = None,
) -> ArchiveService:
    """Register a service for deterministic cleanup by the active test scope."""
    _require_service_scope().append(_TrackedArchiveService(service, background_tasks))
    return service


def make_archive_service(
    settings: Settings,
    vector_store: InMemoryVectorStore | None = None,
) -> ArchiveService:
    # Fail before construction so a caller outside the managed scope cannot
    # accidentally create an unowned model or database resource.
    _require_service_scope()
    background_tasks = BackgroundTaskRegistry()
    return track_archive_service(
        ArchiveService(
            settings,
            vector_store,
            run_background=background_tasks.run,
        ),
        background_tasks,
    )


def _close_archive_services(services: list[_TrackedArchiveService]) -> Exception | None:
    errors: list[Exception] = []
    for tracked in reversed(services):
        try:
            if tracked.background_tasks is not None:
                tracked.background_tasks.stop_accepting()
                tracked.service.signal_background_shutdown()
                tracked.background_tasks.close(None)
            tracked.service.close()
        except Exception as exc:
            errors.append(exc)
    if not errors:
        return None
    if len(errors) == 1:
        return errors[0]
    return ExceptionGroup("multiple ArchiveService instances failed to close", errors)


@contextmanager
def temporary_directory():
    SANDBOX_TMP.mkdir(parents=True, exist_ok=True)
    path = SANDBOX_TMP / f"case-{uuid4().hex}"
    path.mkdir()
    services: list[_TrackedArchiveService] = []
    scope_token = _SERVICE_SCOPES.set((*_SERVICE_SCOPES.get(), services))

    def finalize() -> Exception | None:
        try:
            return _close_archive_services(services)
        finally:
            _SERVICE_SCOPES.reset(scope_token)
            shutil.rmtree(path, ignore_errors=True)

    try:
        yield str(path)
    except BaseException as body_error:
        close_error = finalize()
        if close_error is not None:
            body_error.add_note(f"ArchiveService cleanup also failed: {close_error!r}")
            raise body_error from close_error
        raise
    else:
        close_error = finalize()
        if close_error is not None:
            raise close_error


def make_settings(app_data: Path) -> Settings:
    return Settings(
        app_data=app_data,
        qdrant_url="memory://qdrant",
        qdrant_collection="image_embeddings_v1",
        embedding_dim=32,
        model_id="local_deterministic_image_v1",
        bind_host="127.0.0.1",
        bind_port=8000,
        frontend_dist=app_data.parent / "frontend" / "dist",
    )


def write_synthetic_jpeg(path: Path, color: tuple[int, int, int]) -> None:
    image = Image.new("RGB", (96, 64), color)
    image.save(path, format="JPEG")


def jpeg_bytes(size: tuple[int, int], color: tuple[int, int, int]) -> bytes:
    output = io.BytesIO()
    Image.new("RGB", size, color).save(output, format="JPEG")
    return output.getvalue()


def hash_file(path: Path, algorithm: str = "xxhash64") -> str:
    hasher = make_hasher(algorithm)
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            hasher.update(chunk)
    return hasher.hexdigest()


def derived_artifact_path(service: ArchiveService, artifact) -> Path:
    return service.settings.derived_dir / (artifact["artifact_path"] or artifact["relative_path"])


__all__ = [name for name in globals() if not name.startswith("__")]
