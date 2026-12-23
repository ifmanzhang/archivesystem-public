from __future__ import annotations

import json
from typing import Any, Callable

from backend.app.core.background_work import schedule_background_work
from backend.app.domains.jobs.job_service import JobService
from backend.app.domains.video.video_commands import VideoProcessCommand, VideoStageCommand
from backend.app.domains.video.video_workflow_service import VideoWorkflowService
from backend.app.import_service import ImportService

RunDetached = Callable[[str, Callable[[], None]], None]

_VIDEO_PHASE_BY_STAGE = {
    "video_process": "video_metadata",
    "video_proxy": "video_proxy",
    "video_shot_detect": "video_shot_detect",
    "video_keyframe_extract": "video_keyframe_extract",
    "video_embedding": "video_embedding",
    "video_proxy_cleanup": "video_proxy_cleanup",
}

_VIDEO_STAGE_BY_ITEM_STAGE = {
    "video_proxy": "proxy",
    "video_shot_detect": "shot_detect",
    "video_keyframe_extract": "keyframes",
    "video_embedding": "embeddings",
    "video_proxy_cleanup": "cleanup_proxies",
}


def retry_processing_job(
    job_id: str,
    *,
    jobs: JobService,
    imports: ImportService,
    videos: VideoWorkflowService,
    run_detached: RunDetached,
    mode: str = "retry_all_retryable",
    item_ids: list[str] | None = None,
    policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    prepared = jobs.prepare_runtime_retry(job_id, mode=mode, item_ids=item_ids, policy=policy)
    source = prepared["source_job"]
    retry_policy = prepared["retry_policy"]
    items = prepared["items"]
    kind = str(source["job_kind"] or "")
    if kind == "scan":
        retry_job_id = _retry_scan(source, retry_policy=retry_policy, items=items, jobs=jobs, imports=imports, run_detached=run_detached)
    elif kind == "metadata":
        retry_job_id = _retry_metadata(source, retry_policy=retry_policy, items=items, jobs=jobs, imports=imports, run_detached=run_detached)
    elif kind == "thumbnail":
        retry_job_id = _retry_thumbnails(source, retry_policy=retry_policy, items=items, jobs=jobs, imports=imports, run_detached=run_detached)
    elif kind == "embedding":
        retry_job_id = _retry_embeddings(source, retry_policy=retry_policy, items=items, jobs=jobs, imports=imports, run_detached=run_detached)
    elif kind == "video":
        retry_job_id = _retry_video(source, retry_policy=retry_policy, items=items, jobs=jobs, videos=videos, run_detached=run_detached)
    else:
        raise ValueError(f"retry is not wired for job kind {kind}")
    jobs.mark_runtime_retry_executed(prepared["plan"]["retry_plan_id"], retry_job_id)
    return jobs.get_runtime_job(retry_job_id)


def _retry_scan(
    source: dict[str, Any],
    *,
    retry_policy: dict[str, Any],
    items: list[dict[str, Any]],
    jobs: JobService,
    imports: ImportService,
    run_detached: RunDetached,
) -> str:
    root_id = _required(source.get("root_id"), "scan retry requires root_id")
    relative_paths = _relative_paths(items)
    if not relative_paths:
        raise ValueError("scan retry requires failed items with relative_path")
    options = _json_dict(source.get("options_json"))
    retry_job = jobs.create_processing_job(
        root_id,
        job_type="scan",
        phase="planning",
        scope=_retry_scope(source, items, relative_paths=relative_paths),
        options={**options, "allowed_relative_paths": relative_paths},
        retry_of_job_id=source["job_id"],
        attempt_index=_next_attempt(source),
        retry_policy=retry_policy,
    )

    def run_scan_retry() -> None:
        try:
            imports.scan_root(
                root_id,
                job_id=retry_job["job_id"],
                extract_metadata=bool(options.get("extract_metadata", False)),
                include_jpegs=bool(options.get("include_jpegs", True)),
                allowed_relative_paths=set(relative_paths),
            )
        except Exception as exc:
            jobs.mark_failed(retry_job["job_id"], exc)
            raise

    schedule_background_work(
        run_detached,
        "retry-scan",
        run_scan_retry,
        on_schedule_error=lambda exc: jobs.mark_failed(retry_job["job_id"], exc),
    )
    return retry_job["job_id"]


def _retry_metadata(
    source: dict[str, Any],
    *,
    retry_policy: dict[str, Any],
    items: list[dict[str, Any]],
    jobs: JobService,
    imports: ImportService,
    run_detached: RunDetached,
) -> str:
    root_id = _required(source.get("root_id"), "metadata retry requires root_id")
    asset_ids = _asset_ids(items)
    if not asset_ids:
        raise ValueError("metadata retry requires failed items with asset_id")
    options = _json_dict(source.get("options_json"))
    folder_path = str(source.get("folder_path") or options.get("folder_path") or "")
    retry_job = jobs.create_processing_job(
        root_id,
        job_type="metadata",
        phase="metadata_extracting",
        target_folder_path=folder_path,
        scope=_retry_scope(source, items, asset_ids=asset_ids),
        options={**options, "allowed_asset_ids": asset_ids},
        retry_of_job_id=source["job_id"],
        attempt_index=_next_attempt(source),
        retry_policy=retry_policy,
    )

    def run_metadata_retry() -> None:
        try:
            imports.backfill_metadata(
                root_id,
                options.get("limit"),
                folder_path=folder_path,
                allowed_asset_ids=asset_ids,
                job_id=retry_job["job_id"],
            )
        except Exception as exc:
            jobs.mark_failed(retry_job["job_id"], exc)
            raise

    schedule_background_work(
        run_detached,
        "retry-metadata",
        run_metadata_retry,
        on_schedule_error=lambda exc: jobs.mark_failed(retry_job["job_id"], exc),
    )
    return retry_job["job_id"]


def _retry_thumbnails(
    source: dict[str, Any],
    *,
    retry_policy: dict[str, Any],
    items: list[dict[str, Any]],
    jobs: JobService,
    imports: ImportService,
    run_detached: RunDetached,
) -> str:
    root_id = _required(source.get("root_id"), "thumbnail retry requires root_id")
    asset_ids = _asset_ids(items)
    if not asset_ids:
        raise ValueError("thumbnail retry requires failed items with asset_id")
    options = _json_dict(source.get("options_json"))
    folder_path = str(source.get("folder_path") or options.get("folder_path") or "")
    retry_job = jobs.create_processing_job(
        root_id,
        job_type="thumbnail",
        phase="planning",
        target_folder_path=folder_path,
        scope=_retry_scope(source, items, asset_ids=asset_ids),
        options={**options, "priority_asset_ids": asset_ids, "allowed_asset_ids": asset_ids},
        retry_of_job_id=source["job_id"],
        attempt_index=_next_attempt(source),
        retry_policy=retry_policy,
    )

    def run_thumbnail_retry() -> None:
        try:
            imports.backfill_thumbnails(
                root_id,
                options.get("limit"),
                force=bool(options.get("force", False)),
                folder_path=folder_path,
                priority_asset_ids=asset_ids,
                allowed_asset_ids=asset_ids,
                job_id=retry_job["job_id"],
            )
        except Exception as exc:
            jobs.mark_failed(retry_job["job_id"], exc)
            raise

    schedule_background_work(
        run_detached,
        "retry-thumbnail",
        run_thumbnail_retry,
        on_schedule_error=lambda exc: jobs.mark_failed(retry_job["job_id"], exc),
    )
    return retry_job["job_id"]


def _retry_embeddings(
    source: dict[str, Any],
    *,
    retry_policy: dict[str, Any],
    items: list[dict[str, Any]],
    jobs: JobService,
    imports: ImportService,
    run_detached: RunDetached,
) -> str:
    root_id = _required(source.get("root_id"), "embedding retry requires root_id")
    asset_ids = _asset_ids(items)
    if not asset_ids:
        raise ValueError("embedding retry requires failed items with asset_id")
    options = _json_dict(source.get("options_json"))
    folder_path = str(source.get("folder_path") or options.get("folder_path") or "")
    retry_job = jobs.create_processing_job(
        root_id,
        job_type="embedding",
        phase="planning",
        target_folder_path=folder_path,
        scope=_retry_scope(source, items, asset_ids=asset_ids),
        options={**options, "priority_asset_ids": asset_ids, "allowed_asset_ids": asset_ids},
        retry_of_job_id=source["job_id"],
        attempt_index=_next_attempt(source),
        retry_policy=retry_policy,
    )

    def run_embedding_retry() -> None:
        try:
            imports.backfill_embeddings(
                root_id,
                options.get("limit"),
                folder_path=folder_path,
                priority_asset_ids=asset_ids,
                allowed_asset_ids=asset_ids,
                job_id=retry_job["job_id"],
            )
        except Exception as exc:
            jobs.mark_failed(retry_job["job_id"], exc)
            raise

    schedule_background_work(
        run_detached,
        "retry-embedding",
        run_embedding_retry,
        on_schedule_error=lambda exc: jobs.mark_failed(retry_job["job_id"], exc),
    )
    return retry_job["job_id"]


def _retry_video(
    source: dict[str, Any],
    *,
    retry_policy: dict[str, Any],
    items: list[dict[str, Any]],
    jobs: JobService,
    videos: VideoWorkflowService,
    run_detached: RunDetached,
) -> str:
    root_id = source.get("root_id")
    asset_ids = _asset_ids(items)
    if not asset_ids:
        raise ValueError("video retry requires failed items with asset_id")
    item_stage = _single_stage(items)
    options = _json_dict(source.get("options_json"))
    phase = _VIDEO_PHASE_BY_STAGE.get(item_stage, str(source.get("phase") or "video_metadata"))
    stage = options.get("stage") or _VIDEO_STAGE_BY_ITEM_STAGE.get(item_stage)
    retry_job = jobs.create_video_job(
        root_id=root_id,
        phase=phase,
        scope=_retry_scope(source, items, asset_ids=asset_ids),
        options={**options, "asset_ids": asset_ids},
        retry_of_job_id=source["job_id"],
        attempt_index=_next_attempt(source),
        retry_policy=retry_policy,
    )

    def run_video_retry() -> None:
        try:
            if item_stage == "video_process" or not stage:
                videos.process_videos(
                    VideoProcessCommand.for_retry(
                        options,
                        root_id=root_id,
                        asset_ids=asset_ids,
                        job_id=retry_job["job_id"],
                    )
                )
            else:
                videos.process_video_stage(
                    VideoStageCommand.for_retry(
                        str(stage),
                        options,
                        root_id=root_id,
                        asset_ids=asset_ids,
                        job_id=retry_job["job_id"],
                    )
                )
        except Exception as exc:
            jobs.mark_failed(retry_job["job_id"], exc)
            raise

    schedule_background_work(
        run_detached,
        "retry-video",
        run_video_retry,
        on_schedule_error=lambda exc: jobs.mark_failed(retry_job["job_id"], exc),
    )
    return retry_job["job_id"]


def _asset_ids(items: list[dict[str, Any]]) -> list[str]:
    return _unique_text(item.get("asset_id") for item in items)


def _relative_paths(items: list[dict[str, Any]]) -> list[str]:
    return _unique_text(item.get("relative_path") for item in items)


def _unique_text(values) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        safe = str(value or "").strip()
        if safe and safe not in seen:
            seen.add(safe)
            result.append(safe)
    return result


def _json_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        decoded = json.loads(str(raw))
    except (TypeError, ValueError):
        return {}
    return decoded if isinstance(decoded, dict) else {}


def _retry_scope(
    source: dict[str, Any],
    items: list[dict[str, Any]],
    *,
    asset_ids: list[str] | None = None,
    relative_paths: list[str] | None = None,
) -> dict[str, Any]:
    scope = _json_dict(source.get("scope_json"))
    scope.update(
        {
            "retry_of_job_id": source["job_id"],
            "source_item_ids": [item["item_id"] for item in items],
        }
    )
    if asset_ids is not None:
        scope["asset_ids"] = asset_ids
    if relative_paths is not None:
        scope["relative_paths"] = relative_paths
    return scope


def _single_stage(items: list[dict[str, Any]]) -> str:
    stages = _unique_text(item.get("stage") for item in items)
    if len(stages) != 1:
        raise ValueError("retry selected video items must belong to one stage")
    return stages[0]


def _next_attempt(source: dict[str, Any]) -> int:
    return max(1, int(source.get("attempt_index") or 1)) + 1


def _required(value: Any, message: str) -> str:
    safe = str(value or "").strip()
    if not safe:
        raise ValueError(message)
    return safe


__all__ = ["retry_processing_job"]
