from __future__ import annotations

from backend.app.domains.jobs.job_manager import JobManager
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.domains.jobs.worker_control import job_safe_boundary_decision
from backend.app.domains.video.video_dtos import VideoAssetRow


def start_video_job(
    conn,
    *,
    job_id: str | None,
    root_id: str,
    phase: str,
    item_stage: str,
    assets: list[VideoAssetRow],
) -> str:
    runtime = JobRuntimeService(conn)
    if job_id:
        job = runtime.get_job(job_id)
        if job["job_kind"] != "video":
            raise ValueError("video worker received a non-video job")
        if job_safe_boundary_decision(
            conn,
            job_id,
            phase=phase,
            safe_boundary="video:start",
        )["should_stop"]:
            # The user may cancel after the request has queued the worker but
            # before the worker owns its first item. Leave item creation to an
            # actual run and let the caller publish the cancelled terminal row.
            return job_id
        job = runtime.get_job(job_id)
        if job["status"] in {"queued", "paused"}:
            job = runtime.start_job(job_id, phase=phase, actor="video-worker")
        elif job["status"] == "running":
            job = runtime.heartbeat(job_id, phase=phase)
        elif job["status"] in {"cancelling", "cancelled"}:
            if job["status"] == "cancelling":
                runtime.finish_job(job_id, status="cancelled", phase="cancelled", actor="video-worker")
            conn.commit()
            return job_id
        else:
            raise ValueError(f"cannot start video job from status {job['status']}")
    else:
        job = runtime.create_job(
            job_kind="video",
            root_id=root_id,
            phase=phase,
            total_items=len(assets),
            actor="video-worker",
        )
        job_id = str(job["job_id"])
        job = runtime.start_job(job_id, phase=phase, actor="video-worker")
    if job["status"] != "running":
        if job_safe_boundary_decision(
            conn,
            job_id,
            phase=phase,
            safe_boundary="video:start_transition",
        )["should_stop"]:
            current = runtime.get_job(job_id)
            if current["status"] == "cancelling":
                runtime.finish_job(job_id, status="cancelled", phase="cancelled", actor="video-worker")
            conn.commit()
            return job_id
        job = runtime.get_job(job_id)
        if job["status"] != "running":
            raise ValueError(f"video worker did not acquire running job: {job['status']}")
    runtime.set_job_counts(job_id, total_items=len(assets))
    JobManager(conn).insert_items(
        job_id,
        item_stage,
        [{"asset_id": asset["asset_id"], "relative_path": asset["relative_path"]} for asset in assets],
    )
    conn.commit()
    return job_id
