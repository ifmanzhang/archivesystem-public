from __future__ import annotations

from .dtos.copy import CopyJobPayload
from .dtos.job import JobRow, JobRunResult


class ArchiveServiceJobsFacadeMixin:
    def create_scan_job(self, root_id: str) -> JobRow:
        return self.create_processing_job(root_id, job_type="scan", phase="planning")

    def create_processing_job(self, root_id: str, *, job_type: str, phase: str = "planning") -> JobRow:
        return self._job_service().create_processing_job(root_id, job_type=job_type, phase=phase)

    def create_video_job(
        self,
        *,
        root_id: str | None = None,
        asset_id: str | None = None,
        phase: str = "video_metadata",
    ) -> JobRow:
        return self._job_service().create_video_job(root_id=root_id, asset_id=asset_id, phase=phase)

    def scan_root(
        self,
        root_id: str,
        job_id: str | None = None,
        *,
        extract_metadata: bool = True,
        include_jpegs: bool = True,
        allowed_relative_paths: set[str] | list[str] | None = None,
    ) -> JobRunResult:
        return self._import_service().scan_root(
            root_id,
            job_id=job_id,
            extract_metadata=extract_metadata,
            include_jpegs=include_jpegs,
            allowed_relative_paths=allowed_relative_paths,
        )

    def backfill_metadata(
        self,
        root_id: str,
        limit: int | None = None,
        *,
        folder_path: str | None = None,
        job_id: str | None = None,
    ) -> JobRunResult:
        return self._import_service().backfill_metadata(root_id, limit=limit, folder_path=folder_path, job_id=job_id)

    def backfill_thumbnails(
        self,
        root_id: str,
        limit: int | None = None,
        *,
        force: bool = False,
        folder_path: str | None = None,
        priority_asset_ids: list[str] | None = None,
        job_id: str | None = None,
    ) -> JobRunResult:
        del force
        return self._import_service().backfill_thumbnails(
            root_id,
            limit=limit,
            folder_path=folder_path,
            priority_asset_ids=priority_asset_ids,
            job_id=job_id,
        )

    def backfill_embeddings(
        self,
        root_id: str,
        limit: int | None = None,
        *,
        folder_path: str | None = None,
        priority_asset_ids: list[str] | None = None,
        job_id: str | None = None,
    ) -> JobRunResult:
        return self._import_service().backfill_embeddings(
            root_id,
            limit=limit,
            folder_path=folder_path,
            priority_asset_ids=priority_asset_ids,
            job_id=job_id,
        )

    def list_jobs(self, limit: int = 50) -> list[JobRow]:
        return self._job_service().list_jobs(limit=limit)

    def cancel_job(self, job_id: str) -> JobRow:
        return self._job_service().cancel_job(job_id)

    def pause_job(self, job_id: str) -> JobRow:
        return self._job_service().pause_job(job_id)

    def resume_job(self, job_id: str) -> JobRow:
        return self._job_service().resume_job(job_id)

    def create_copy_job(self, **kwargs) -> CopyJobPayload | list[CopyJobPayload]:
        return self._copy_job_service().create_job(**kwargs)

    def list_copy_jobs(self, limit: int = 50) -> list[CopyJobPayload]:
        return self._copy_job_service().list_jobs(limit=limit)

    def get_copy_job(self, job_id: str) -> CopyJobPayload:
        return self._copy_job_service().get_job(job_id)

    def pause_copy_job(self, job_id: str) -> CopyJobPayload:
        return self._copy_job_service().pause_job(job_id)

    def cancel_copy_job(self, job_id: str) -> CopyJobPayload:
        return self._copy_job_service().cancel_job(job_id)

    def resume_copy_job(self, job_id: str) -> CopyJobPayload:
        return self._copy_job_service().resume_job(job_id)

    def _ensure_no_active_root_jobs(self, root_id: str | None, *, exclude_job_id: str | None = None) -> None:
        return self._job_service().ensure_no_active_root_jobs(root_id, exclude_job_id=exclude_job_id)
