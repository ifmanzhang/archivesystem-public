from __future__ import annotations

from pathlib import Path
import time
from typing import Any, Callable

from backend.app.domains.jobs.job_manager import JobManager
from backend.app.domains.scanner.scanner_db import mark_asset_thumbnail_failed
from backend.app.domains.scanner.scanner_jobs import (
    WorkerJobCancelledBeforeStart,
    finish_job,
    job_run_result,
    mark_job_failed,
    start_or_resume_job,
)
from backend.app.domains.scanner.scanner_models import ScanStats, ThumbnailTask
from backend.app.domains.scanner.scanner_progress import job_lifecycle_decision, prioritize_rows, update_job
from backend.app.domains.scanner.scanner_queries import missing_thumbnail_rows


def backfill_missing_thumbnails(
    conn,
    *,
    root_id: str,
    root_path: Path,
    sidecar_path: Path,
    limit: int | None = None,
    folder_path: str | None = None,
    thumbnail_workers: int = 4,
    raw_full_decode_fallback: bool = True,
    maybe_write_thumbnail: Callable[..., bool],
) -> dict[str, Any]:
    job_id = start_or_resume_job(conn, job_id=None, root_id=root_id, job_type="thumbnail", phase="planning")
    stats = ScanStats()

    rows = missing_thumbnail_rows(conn, root_id=root_id, folder_path=folder_path, limit=limit)
    JobManager(conn).insert_items(
        job_id,
        "thumbnailing",
        [{"asset_id": str(row["asset_id"]), "relative_path": str(row["relative_path"])} for row in rows],
    )
    stats.total_files = len(rows)
    update_job(conn, job_id, stats, phase="thumbnailing", force=True)

    try:
        for row in rows:
            if job_lifecycle_decision(conn, job_id, phase="thumbnailing", safe_boundary="thumbnail:serial")["should_stop"]:
                break
            stats.processed_files += 1
            file_path = root_path / row["relative_path"]
            JobManager(conn).update_item(
                job_id=job_id,
                stage="thumbnailing",
                asset_id=row["asset_id"],
                status="running",
            )
            try:
                if not file_path.exists() or not file_path.is_file():
                    raise FileNotFoundError("source file is missing; cannot build thumbnail")
                if maybe_write_thumbnail(conn, row["asset_id"], file_path, sidecar_path):
                    stats.updated_assets += 1
                    conn.execute(
                        """
                        UPDATE assets
                        SET scan_error=CASE WHEN scan_status='failed' THEN scan_error ELSE NULL END,
                            updated_at=CURRENT_TIMESTAMP
                        WHERE asset_id=?
                        """,
                        (row["asset_id"],),
                    )
                    conn.commit()
                    JobManager(conn).update_item(
                        job_id=job_id,
                        stage="thumbnailing",
                        asset_id=row["asset_id"],
                        status="done",
                    )
                else:
                    stats.failed_files += 1
                    error_message = "Cannot build thumbnail from this file"
                    mark_asset_thumbnail_failed(conn, row["asset_id"], error_message)
                    JobManager(conn).update_item(
                        job_id=job_id,
                        stage="thumbnailing",
                        asset_id=row["asset_id"],
                        status="failed",
                        error_message=error_message,
                    )
            except Exception as exc:
                stats.failed_files += 1
                error_message = f"Thumbnail generation failed: {exc}"
                mark_asset_thumbnail_failed(conn, row["asset_id"], error_message)
                JobManager(conn).update_item(
                    job_id=job_id,
                    stage="thumbnailing",
                    asset_id=row["asset_id"],
                    status="failed",
                    error_message=error_message,
                )
            update_job(conn, job_id, stats, phase="thumbnailing")

        cancelled = bool(job_lifecycle_decision(conn, job_id, phase="thumbnailing", safe_boundary="thumbnail:serial_final")["should_stop"])
        final_status = "cancelled" if cancelled else "completed_with_errors" if stats.failed_files else "completed"
        finish_job(conn, job_id, stats, status=final_status, phase="cancelled" if cancelled else "completed")
    except Exception as exc:
        mark_job_failed(conn, job_id, exc)
        raise

    return job_run_result(conn, job_id)


def backfill_missing_thumbnails_parallel(
    conn,
    *,
    root_id: str,
    root_path: Path,
    sidecar_path: Path,
    limit: int | None = None,
    folder_path: str | None = None,
    priority_asset_ids: list[str] | None = None,
    allowed_asset_ids: list[str] | set[str] | None = None,
    thumbnail_workers: int = 4,
    thumbnail_item_timeout_seconds: float | None = None,
    raw_full_decode_fallback: bool = True,
    job_id: str | None = None,
    build_thumbnail_results: Callable[..., Any],
    write_thumbnail_artifact: Callable[..., str],
) -> dict[str, Any]:
    try:
        job_id = start_or_resume_job(conn, job_id=job_id, root_id=root_id, job_type="thumbnail", phase="planning")
    except WorkerJobCancelledBeforeStart as cancelled:
        return job_run_result(conn, cancelled.job_id)
    stats = ScanStats()

    rows = missing_thumbnail_rows(conn, root_id=root_id, folder_path=folder_path, asset_ids=allowed_asset_ids, limit=limit)
    rows = prioritize_rows(rows, priority_asset_ids, key="asset_id")
    tasks = [ThumbnailTask(str(row["asset_id"]), root_path / str(row["relative_path"])) for row in rows]
    JobManager(conn).insert_items(
        job_id,
        "thumbnailing",
        [{"asset_id": str(row["asset_id"]), "relative_path": str(row["relative_path"])} for row in rows],
    )
    conn.commit()
    stats.total_files = len(tasks)
    update_job(conn, job_id, stats, phase="thumbnailing", force=True)
    last_wait_heartbeat = 0.0

    def heartbeat_while_waiting() -> None:
        nonlocal last_wait_heartbeat
        now = time.monotonic()
        if now - last_wait_heartbeat < 2.0:
            return
        try:
            update_job(conn, job_id, stats, phase="thumbnailing", force=True)
            last_wait_heartbeat = now
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass

    try:
        for result in build_thumbnail_results(
            tasks,
            workers=thumbnail_workers,
            item_timeout_seconds=thumbnail_item_timeout_seconds,
            raw_full_decode_fallback=raw_full_decode_fallback,
            on_wait=heartbeat_while_waiting,
        ):
            if job_lifecycle_decision(conn, job_id, phase="thumbnailing", safe_boundary="thumbnail:parallel_item")["should_stop"]:
                break
            asset_id = str(result.task.asset_id)
            JobManager(conn).update_item(job_id=job_id, stage="thumbnailing", asset_id=asset_id, status="running")
            conn.commit()
            stats.processed_files += 1
            if result.thumbnail is not None:
                try:
                    write_thumbnail_artifact(
                        conn,
                        asset_id,
                        result.thumbnail,
                        sidecar_path,
                        commit=False,
                        generation_method=result.generation_method,
                    )
                    stats.updated_assets += 1
                    conn.execute(
                        """
                        UPDATE assets
                        SET scan_error=CASE WHEN scan_status='failed' THEN scan_error ELSE NULL END,
                            updated_at=CURRENT_TIMESTAMP
                        WHERE asset_id=?
                        """,
                        (asset_id,),
                    )
                except Exception as exc:
                    stats.failed_files += 1
                    mark_asset_thumbnail_failed(conn, asset_id, f"Thumbnail write failed: {exc}", commit=False)
                    JobManager(conn).update_item(
                        job_id=job_id,
                        stage="thumbnailing",
                        asset_id=asset_id,
                        status="failed",
                        error_message=str(exc),
                    )
                    update_job(conn, job_id, stats, phase="thumbnailing", force=True)
                    continue
                JobManager(conn).update_item(job_id=job_id, stage="thumbnailing", asset_id=asset_id, status="done")
            else:
                stats.failed_files += 1
                error_message = result.error or "Cannot build thumbnail from this file"
                mark_asset_thumbnail_failed(conn, asset_id, error_message, commit=False)
                JobManager(conn).update_item(
                    job_id=job_id,
                    stage="thumbnailing",
                    asset_id=asset_id,
                    status="failed",
                    error_message=error_message,
                )
            update_job(conn, job_id, stats, phase="thumbnailing", force=True)
            if job_lifecycle_decision(conn, job_id, phase="thumbnailing", safe_boundary="thumbnail:parallel_commit")["should_stop"]:
                break
        update_job(conn, job_id, stats, phase="thumbnailing", force=True)

        cancelled = bool(job_lifecycle_decision(conn, job_id, phase="thumbnailing", safe_boundary="thumbnail:parallel_final")["should_stop"])
        final_status = "cancelled" if cancelled else "completed_with_errors" if stats.failed_files else "completed"
        finish_job(conn, job_id, stats, status=final_status, phase="cancelled" if cancelled else "completed")
    except Exception as exc:
        mark_job_failed(conn, job_id, exc)
        raise

    return job_run_result(conn, job_id)
