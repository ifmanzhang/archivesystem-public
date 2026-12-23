from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.app.domains.jobs.job_manager import JobManager
from backend.app.infrastructure.exiftool.metadata import MetadataBatchExtractor, extract_metadata, extract_metadata_batch
from backend.app.domains.scanner.scanner_db import replace_metadata
from backend.app.domains.scanner.scanner_jobs import (
    WorkerJobCancelledBeforeStart,
    finish_job,
    job_run_result,
    mark_job_failed,
    start_or_resume_job,
)
from backend.app.domains.scanner.scanner_models import ScanStats
from backend.app.domains.scanner.scanner_progress import job_lifecycle_decision, update_job
from backend.app.domains.scanner.scanner_queries import metadata_backfill_rows
from backend.app.domains.assets.shot_dates import materialized_shot_date_fields


def backfill_metadata(
    conn,
    *,
    root_id: str,
    root_path: Path,
    exiftool_path: Path | None = None,
    limit: int | None = None,
    folder_path: str | None = None,
    allowed_asset_ids: list[str] | set[str] | None = None,
    job_id: str | None = None,
    metadata_workers: int = 1,
    extract_metadata_func=extract_metadata,
    extract_metadata_batch_func=extract_metadata_batch,
) -> dict[str, Any]:
    try:
        job_id = start_or_resume_job(conn, job_id=job_id, root_id=root_id, job_type="metadata", phase="metadata_extracting")
    except WorkerJobCancelledBeforeStart as cancelled:
        return job_run_result(conn, cancelled.job_id)
    stats = ScanStats()
    rows = metadata_backfill_rows(conn, root_id=root_id, folder_path=folder_path, asset_ids=allowed_asset_ids, limit=limit)
    JobManager(conn).insert_items(
        job_id,
        "metadata",
        [{"asset_id": row["asset_id"], "relative_path": row["relative_path"]} for row in rows],
    )
    stats.total_files = len(rows)
    update_job(conn, job_id, stats, phase="metadata_extracting", force=True)
    try:
        workers = max(1, int(metadata_workers or 1))
        batch_size = 64 * workers if exiftool_path and exiftool_path.exists() else 1
        with MetadataBatchExtractor(exiftool_path, workers=workers) as metadata_extractor:
            for start in range(0, len(rows), batch_size):
                if job_lifecycle_decision(conn, job_id, phase="metadata_extracting", safe_boundary="metadata:batch")["should_stop"]:
                    break
                batch = rows[start : start + batch_size]
                existing: list[tuple[Any, Path]] = []
                for row in batch:
                    file_path = root_path / row["relative_path"]
                    JobManager(conn).update_item(job_id=job_id, stage="metadata", asset_id=row["asset_id"], status="running")
                    if file_path.exists() and file_path.is_file():
                        existing.append((row, file_path))
                        continue
                    mark_missing_metadata_source(conn, row, stats=stats, job_id=job_id)
                if not existing:
                    update_job(conn, job_id, stats, phase="metadata_extracting")
                    continue

                if batch_size == 1:
                    extracted = {
                        file_path: extract_metadata_func(file_path, exiftool_path)
                        for _, file_path in existing
                    }
                elif extract_metadata_batch_func is not extract_metadata_batch:
                    extracted = extract_metadata_batch_func([file_path for _, file_path in existing], exiftool_path)
                else:
                    extracted = metadata_extractor.extract_batch([file_path for _, file_path in existing])
                for row, file_path in existing:
                    if job_lifecycle_decision(conn, job_id, phase="metadata_extracting", safe_boundary="metadata:item")["should_stop"]:
                        break
                    stats.processed_files += 1
                    try:
                        metadata, metadata_error = extracted.get(file_path, ({}, "ExifTool returned no metadata for this file"))
                        file_format = metadata.get("file_format") or row["file_format"] or file_path.suffix.lower().lstrip(".") or "unknown"
                        shot_at = metadata.get("shot_at")
                        shot_dates = materialized_shot_date_fields(shot_at)
                        conn.execute(
                            """
                            UPDATE assets
                            SET file_format=?,
                                camera_make=?,
                                camera_model=?,
                                lens_model=?,
                                shot_at=?,
                                shot_date=?,
                                shot_year=?,
                                shot_month=?,
                                shot_day=?,
                                scan_status=?,
                                scan_error=?,
                                updated_at=CURRENT_TIMESTAMP
                            WHERE asset_id=?
                            """,
                            (
                                file_format,
                                metadata.get("camera_make"),
                                metadata.get("camera_model"),
                                metadata.get("lens_model"),
                                shot_at,
                                shot_dates["shot_date"],
                                shot_dates["shot_year"],
                                shot_dates["shot_month"],
                                shot_dates["shot_day"],
                                "metadata_only" if metadata_error else "indexed",
                                metadata_error,
                                row["asset_id"],
                            ),
                        )
                        replace_metadata(conn, row["asset_id"], metadata)
                        stats.updated_assets += 1
                        JobManager(conn).update_item(job_id=job_id, stage="metadata", asset_id=row["asset_id"], status="done")
                    except Exception as exc:
                        mark_metadata_failed(conn, row["asset_id"], str(exc), stats=stats, job_id=job_id)
                    update_job(conn, job_id, stats, phase="metadata_extracting")
        cancelled = bool(job_lifecycle_decision(conn, job_id, phase="metadata_extracting", safe_boundary="metadata:final")["should_stop"])
        final_status = "cancelled" if cancelled else "completed_with_errors" if stats.failed_files else "completed"
        finish_job(conn, job_id, stats, status=final_status, phase="cancelled" if cancelled else "completed")
    except Exception as exc:
        mark_job_failed(conn, job_id, exc)
        raise
    return job_run_result(conn, job_id)


def mark_missing_metadata_source(conn, row, *, stats: ScanStats, job_id: str) -> None:
    stats.processed_files += 1
    stats.failed_files += 1
    conn.execute(
        """
        UPDATE assets
        SET scan_status='metadata_only',
            scan_error=?,
            updated_at=CURRENT_TIMESTAMP
        WHERE asset_id=?
        """,
        ("Source file is missing", row["asset_id"]),
    )
    JobManager(conn).update_item(
        job_id=job_id,
        stage="metadata",
        asset_id=row["asset_id"],
        status="failed",
        error_message="Source file is missing",
    )


def mark_metadata_failed(conn, asset_id: str, error_message: str, *, stats: ScanStats, job_id: str) -> None:
    stats.failed_files += 1
    conn.execute(
        """
        UPDATE assets
        SET scan_status='metadata_only',
            scan_error=?,
            updated_at=CURRENT_TIMESTAMP
        WHERE asset_id=?
        """,
        (error_message, asset_id),
    )
    JobManager(conn).update_item(
        job_id=job_id,
        stage="metadata",
        asset_id=asset_id,
        status="failed",
        error_message=error_message,
    )
