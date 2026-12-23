from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

from backend.app.domains.jobs.job_manager import JobManager
from backend.app.domains.jobs.runtime import TERMINAL_JOB_STATUSES, JobRuntimeService
from backend.app.domains.jobs.worker_control import job_safe_boundary_decision
from backend.app.domains.video.diagnostics.video_workflow_diagnostics import video_stage_result_diagnostic
from backend.app.domains.video.video_dtos import VideoAssetRow, VideoStageResult
from backend.app.domains.video.video_job_result import video_job_result, video_progress_payload
from backend.app.domains.video.video_proxy_cancel import VideoProxyCancelled


VideoAssetAction = Callable[[VideoAssetRow, Path | None, Callable[[], bool]], int]


@dataclass(frozen=True, slots=True)
class VideoAssetBatchPolicy:
    phase: str
    item_stage: str
    running_phase: str
    final_phase: str
    asset_loop_boundary: str
    proxy_boundary: str
    final_boundary: str
    diagnostic_stage: str
    diagnostic_profile: Literal["full", "stage"]
    source_required: bool = True
    mark_asset_indexed_on_success: bool = False


@dataclass(slots=True)
class _VideoAssetBatchCounts:
    processed: int = 0
    updated: int = 0
    failed: int = 0
    skipped: int = 0


def run_video_asset_batch(
    conn,
    *,
    job_id: str,
    assets: list[VideoAssetRow],
    root_path: Path,
    asset_source_path: Callable[[Path, VideoAssetRow], Path],
    action: VideoAssetAction,
    policy: VideoAssetBatchPolicy,
) -> VideoStageResult:
    counts = _VideoAssetBatchCounts()
    cancelled_during_asset = False

    def cancel_requested() -> bool:
        return _should_stop(
            conn,
            job_id=job_id,
            phase=policy.phase,
            safe_boundary=policy.proxy_boundary,
        )

    try:
        for asset in assets:
            if _should_stop(
                conn,
                job_id=job_id,
                phase=policy.phase,
                safe_boundary=policy.asset_loop_boundary,
            ):
                break
            _mark_asset_running(
                conn,
                job_id=job_id,
                item_stage=policy.item_stage,
                running_phase=policy.running_phase,
                asset_id=asset["asset_id"],
                processed=counts.processed,
            )
            counts.processed += 1
            source_path: Path | None = None
            try:
                if policy.source_required:
                    try:
                        source_path = asset_source_path(root_path, asset)
                    except FileNotFoundError as exc:
                        counts.skipped += 1
                        _mark_asset_missing(
                            conn,
                            job_id=job_id,
                            item_stage=policy.item_stage,
                            asset=asset,
                            error_message=str(exc),
                        )
                        _update_job_counts(conn, job_id=job_id, counts=counts)
                        continue
                counts.updated += int(action(asset, source_path, cancel_requested) or 0)
                if policy.mark_asset_indexed_on_success:
                    _mark_asset_indexed(conn, asset_id=asset["asset_id"])
            except VideoProxyCancelled as exc:
                cancelled_during_asset = True
                _mark_asset_cancelled(
                    conn,
                    job_id=job_id,
                    item_stage=policy.item_stage,
                    asset_id=asset["asset_id"],
                    error_message=str(exc),
                )
                _update_job_counts(conn, job_id=job_id, counts=counts)
                break
            except Exception as exc:
                counts.failed += 1
                _mark_asset_failed(
                    conn,
                    job_id=job_id,
                    item_stage=policy.item_stage,
                    asset_id=asset["asset_id"],
                    error_message=str(exc),
                )
            else:
                _mark_asset_done(
                    conn,
                    job_id=job_id,
                    item_stage=policy.item_stage,
                    asset_id=asset["asset_id"],
                )
            _update_job_counts(conn, job_id=job_id, counts=counts)

        cancelled = cancelled_during_asset or _should_stop(
            conn,
            job_id=job_id,
            phase=policy.phase,
            safe_boundary=policy.final_boundary,
        )
        final_status = "cancelled" if cancelled else "completed_with_errors" if counts.failed else "completed"
        _finish_job(
            conn,
            job_id=job_id,
            final_phase=policy.final_phase,
            final_status=final_status,
            counts=counts,
            cancelled=cancelled,
        )
        result = video_job_result(conn, job_id)
        video_stage_result_diagnostic(
            stage=policy.diagnostic_stage,
            status=final_status,
            result=result,
            profile=policy.diagnostic_profile,
        )
        return result
    except Exception as exc:
        fail_video_job_preserving_error(conn, job_id=job_id, error=exc)
        raise


def fail_video_job_preserving_error(conn, *, job_id: str | None, error: Exception) -> None:
    if not job_id:
        return
    try:
        runtime = JobRuntimeService(conn)
        if not runtime.job_exists(job_id):
            return
        job = runtime.get_job(job_id)
        if job["status"] not in TERMINAL_JOB_STATUSES:
            runtime.fail_job(job_id, error, actor="video-worker")
        conn.commit()
    except Exception as finalization_error:
        try:
            conn.rollback()
        except Exception as rollback_error:
            error.add_note(f"Video job failure rollback also failed: {rollback_error!r}")
        error.add_note(f"Video job failure finalization also failed: {finalization_error!r}")


def _should_stop(conn, *, job_id: str, phase: str, safe_boundary: str) -> bool:
    return bool(
        job_safe_boundary_decision(
            conn,
            job_id,
            phase=phase,
            safe_boundary=safe_boundary,
        )["should_stop"]
    )


def _mark_asset_running(
    conn,
    *,
    job_id: str,
    item_stage: str,
    running_phase: str,
    asset_id: str,
    processed: int,
) -> None:
    manager = JobManager(conn)
    manager.update_item(job_id=job_id, stage=item_stage, asset_id=asset_id, status="running")
    manager.heartbeat(job_id, scan_phase=running_phase, processed_files=processed)
    conn.commit()


def _mark_asset_missing(
    conn,
    *,
    job_id: str,
    item_stage: str,
    asset: VideoAssetRow,
    error_message: str,
) -> None:
    JobManager(conn).update_item(
        job_id=job_id,
        stage=item_stage,
        asset_id=asset["asset_id"],
        status="skipped",
        error_message=error_message,
    )
    conn.execute(
        """
        UPDATE assets
        SET file_status='missing',
            scan_status=CASE WHEN scan_status='failed' THEN 'metadata_only' ELSE scan_status END,
            scan_error=?,
            updated_at=CURRENT_TIMESTAMP
        WHERE asset_id=?
        """,
        (error_message, asset["asset_id"]),
    )


def _mark_asset_indexed(conn, *, asset_id: str) -> None:
    conn.execute(
        """
        UPDATE assets
        SET scan_status='indexed',
            scan_error=NULL,
            updated_at=CURRENT_TIMESTAMP
        WHERE asset_id=?
        """,
        (asset_id,),
    )


def _mark_asset_failed(
    conn,
    *,
    job_id: str,
    item_stage: str,
    asset_id: str,
    error_message: str,
) -> None:
    JobManager(conn).update_item(
        job_id=job_id,
        stage=item_stage,
        asset_id=asset_id,
        status="failed",
        error_message=error_message,
    )
    conn.execute(
        """
        UPDATE assets
        SET scan_status='failed', scan_error=?, updated_at=CURRENT_TIMESTAMP
        WHERE asset_id=?
        """,
        (error_message, asset_id),
    )


def _mark_asset_done(conn, *, job_id: str, item_stage: str, asset_id: str) -> None:
    JobManager(conn).update_item(job_id=job_id, stage=item_stage, asset_id=asset_id, status="done")


def _mark_asset_cancelled(
    conn,
    *,
    job_id: str,
    item_stage: str,
    asset_id: str,
    error_message: str,
) -> None:
    JobManager(conn).update_item(
        job_id=job_id,
        stage=item_stage,
        asset_id=asset_id,
        status="cancelled",
        error_message=error_message,
    )


def _update_job_counts(conn, *, job_id: str, counts: _VideoAssetBatchCounts) -> None:
    JobRuntimeService(conn).heartbeat(
        job_id,
        processed_items=counts.processed,
        progress=video_progress_payload(
            processed=counts.processed,
            updated=counts.updated,
            failed=counts.failed,
            skipped=counts.skipped,
        ),
    )
    conn.commit()


def _finish_job(
    conn,
    *,
    job_id: str,
    final_phase: str,
    final_status: str,
    counts: _VideoAssetBatchCounts,
    cancelled: bool,
) -> None:
    runtime = JobRuntimeService(conn)
    finished = runtime.finish_job(
        job_id,
        status=final_status,
        phase="cancelled" if cancelled else final_phase,
        actor="video-worker",
    )
    if finished["status"] == final_status:
        runtime.set_job_counts(
            job_id,
            processed_items=counts.processed,
            progress=video_progress_payload(
                processed=counts.processed,
                updated=counts.updated,
                failed=counts.failed,
                skipped=counts.skipped,
            ),
        )
    conn.commit()


__all__ = [
    "VideoAssetBatchPolicy",
    "fail_video_job_preserving_error",
    "run_video_asset_batch",
]
