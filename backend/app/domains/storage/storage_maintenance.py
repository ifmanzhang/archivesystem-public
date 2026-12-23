from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from typing import Any, Callable

from backend.app.core.config import Settings
from backend.app.infrastructure.sqlite.database import rows_to_dicts
from backend.app.dtos.storage import (
    CompactJobHistoryResult,
    DatabaseStatsDto,
    JobItemStatsDto,
    LegacyVideoProxyCleanupResult,
    StorageMaintenanceResult,
)
from backend.app.core.path_utils import artifact_relative_path_for, canonical_artifact_type
from backend.app.core.security import ensure_app_derived
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.domains.storage.job_history_retention import (
    JobHistoryRetentionPolicy,
    split_retained_and_compacted_job_ids,
    terminal_status_params,
    terminal_status_placeholders,
)
from backend.app.infrastructure.sqlite.transactions import transaction

IMAGE_CLUSTER_RESULT_TTL_SECONDS = 24 * 60 * 60


def compact_job_history(
    conn,
    *,
    keep_recent_jobs: int = 30,
    prune_terminal_pending: bool = True,
    policy: JobHistoryRetentionPolicy | None = None,
) -> CompactJobHistoryResult:
    retention = policy or JobHistoryRetentionPolicy.from_legacy_args(
        keep_recent_jobs=keep_recent_jobs,
        prune_terminal_pending=prune_terminal_pending,
    )
    with transaction(conn, mode="IMMEDIATE"):
        return _compact_canonical_job_history(conn, retention)


def _compact_canonical_job_history(conn, policy: JobHistoryRetentionPolicy) -> CompactJobHistoryResult:
    placeholders = terminal_status_placeholders()
    terminal_jobs = conn.execute(
        f"""
        SELECT job_id, job_kind, status, progress_json, created_at, started_at, finished_at
        FROM jobs
        WHERE status IN ({placeholders})
        ORDER BY datetime(COALESCE(finished_at, started_at, created_at)) DESC,
                 created_at DESC,
                 job_id DESC
        """,
        terminal_status_params(),
    ).fetchall()
    rows_by_cohort: dict[str, list[Any]] = {"copy": [], "non_copy": []}
    for row in terminal_jobs:
        cohort = "copy" if row["job_kind"] == "copy_verify" else "non_copy"
        rows_by_cohort[cohort].append(row)

    # Preserve the two historical quotas: one for copy/verify and one shared by
    # every non-copy workflow. A quota per job kind would silently multiply the
    # configured retention ceiling as new workflow kinds are added.
    keep_ids: set[str] = set()
    compact_ids: list[str] = []
    for rows in rows_by_cohort.values():
        retained_for_kind, compacted_for_kind = split_retained_and_compacted_job_ids(rows, policy)
        keep_ids.update(retained_for_kind)
        compact_ids.extend(compacted_for_kind)

    detail_job_ids = _job_ids_with_details(conn, compact_ids)
    progress_by_job_id = {str(row["job_id"]): _json_dict(row["progress_json"]) for row in terminal_jobs}
    pending_compaction = [
        job_id
        for job_id in compact_ids
        if job_id in detail_job_ids or not bool(progress_by_job_id[job_id].get("compacted_items"))
    ]

    runtime = JobRuntimeService(conn)
    deleted_old_items = runtime.compact_items_for_jobs(pending_compaction)
    deleted_terminal_pending = 0
    if policy.prune_terminal_pending:
        deleted_terminal_pending = runtime.prune_pending_items_for_terminal_jobs(keep_ids)
    return {
        "kept_recent_jobs": len(keep_ids),
        "compacted_jobs": len(pending_compaction),
        "deleted_old_items": deleted_old_items,
        "deleted_terminal_pending_items": deleted_terminal_pending,
    }


def _job_ids_with_details(conn, job_ids: list[str]) -> set[str]:
    if not job_ids:
        return set()
    placeholders = ",".join("?" for _ in job_ids)
    rows = conn.execute(
        f"""
        SELECT job_id FROM job_items WHERE job_id IN ({placeholders})
        UNION
        SELECT job_id FROM job_events WHERE job_id IN ({placeholders})
        """,
        [*job_ids, *job_ids],
    ).fetchall()
    return {str(row["job_id"]) for row in rows}


def run_storage_maintenance(
    settings: Settings,
    conn,
    *,
    cleanup_temp_video_proxies: Callable[[], int],
    keep_recent_jobs: int = 30,
    checkpoint: bool = True,
    vacuum: bool = False,
    cleanup_temp_video_proxies_enabled: bool = True,
    cleanup_legacy_video_proxies_enabled: bool = True,
    cleanup_image_cluster_results_enabled: bool = True,
) -> StorageMaintenanceResult:
    compacted = compact_job_history(conn, keep_recent_jobs=keep_recent_jobs)
    temp_proxy_folders = cleanup_temp_video_proxies() if cleanup_temp_video_proxies_enabled else 0
    legacy_proxy = cleanup_legacy_video_proxies(settings, conn) if cleanup_legacy_video_proxies_enabled else {"deleted_files": 0, "deleted_bytes": 0}
    image_cluster_results = (
        cleanup_expired_image_cluster_results(settings) if cleanup_image_cluster_results_enabled else {"deleted_files": 0, "deleted_bytes": 0}
    )
    checkpoint_result = None
    if checkpoint:
        checkpoint_result = [dict(row) for row in conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()]
    if vacuum:
        conn.execute("VACUUM")
    conn.execute("PRAGMA optimize")
    # Operational checkpoint: WAL checkpoint/VACUUM cannot be wrapped in the
    # same explicit transaction as history compaction or filesystem cleanup.
    conn.commit()
    return {
        "job_history": compacted,
        "deleted_temp_video_proxy_folders": temp_proxy_folders,
        "legacy_video_proxies": legacy_proxy,
        "image_cluster_results": image_cluster_results,
        "wal_checkpoint": checkpoint_result,
        "vacuum": vacuum,
        "database": database_stats(settings, conn),
    }


def cleanup_expired_image_cluster_results(
    settings: Settings,
    *,
    max_age_seconds: int = IMAGE_CLUSTER_RESULT_TTL_SECONDS,
    now: float | None = None,
) -> LegacyVideoProxyCleanupResult:
    cluster_dir = settings.temp_dir / "image_clusters"
    if not cluster_dir.exists():
        return {"deleted_files": 0, "deleted_bytes": 0}
    cutoff = (now if now is not None else time.time()) - max_age_seconds
    stop = cluster_dir.resolve()
    deleted = 0
    deleted_bytes = 0
    for path in sorted(cluster_dir.rglob("*.json")):
        if not path.is_file():
            continue
        try:
            resolved = path.resolve()
            if resolved.parent != stop and stop not in resolved.parents:
                continue
            stat = path.stat()
            if stat.st_mtime > cutoff:
                continue
            deleted_bytes += stat.st_size
            path.unlink()
            deleted += 1
            _prune_empty_parents(path.parent, stop_at=cluster_dir)
        except OSError:
            continue
    return {"deleted_files": deleted, "deleted_bytes": deleted_bytes}


def migrate_legacy_sidecars(settings: Settings, conn) -> dict[str, int]:
    ensure_app_derived(settings.app_data)
    rows = conn.execute(
        """
        SELECT d.artifact_id, d.asset_id, d.artifact_type,
               COALESCE(d.artifact_path, d.relative_path) AS old_relative_path,
               r.sidecar_path
        FROM derived_artifacts d
        JOIN assets a ON a.asset_id=d.asset_id
        JOIN library_roots r ON r.root_id=a.root_id
        WHERE r.sidecar_path<>?
        """,
        (str(settings.derived_dir),),
    ).fetchall()
    copied = 0
    skipped = 0
    prepared: list[dict[str, Any]] = []
    for row in rows:
        artifact_type = canonical_artifact_type(row["artifact_type"])
        if artifact_type not in {"thumbnail", "full_preview"}:
            skipped += 1
            continue
        new_relative = artifact_relative_path_for(row["asset_id"], artifact_type)
        target = settings.derived_dir / new_relative
        source = Path(row["sidecar_path"]) / row["old_relative_path"]
        try:
            if not target.exists() and source.exists() and source.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
                copied += 1
            if target.exists() and target.is_file():
                prepared.append(
                    {
                        "row": row,
                        "artifact_type": artifact_type,
                        "new_relative": new_relative,
                        "source": str(source),
                        "size_bytes": target.stat().st_size,
                    }
                )
            else:
                skipped += 1
        except OSError:
            skipped += 1

    # Copy/stat completes before the catalog write transaction starts. Publish
    # every prepared path update as one atomic catalog change.
    with transaction(conn, mode="IMMEDIATE"):
        for item in prepared:
            row = item["row"]
            artifact_type = item["artifact_type"]
            new_relative = item["new_relative"]
            source = item["source"]
            size_bytes = item["size_bytes"]
            existing = conn.execute(
                """
                SELECT artifact_id
                FROM derived_artifacts
                WHERE asset_id=? AND artifact_type=? AND artifact_id<>?
                """,
                (row["asset_id"], artifact_type, row["artifact_id"]),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE derived_artifacts
                    SET artifact_path=?,
                        relative_path=?,
                        legacy_path=COALESCE(legacy_path, ?),
                        size_bytes=?,
                        updated_at=CURRENT_TIMESTAMP
                    WHERE artifact_id=?
                    """,
                    (new_relative, new_relative, source, size_bytes, existing["artifact_id"]),
                )
                conn.execute("DELETE FROM derived_artifacts WHERE artifact_id=?", (row["artifact_id"],))
            else:
                conn.execute(
                    """
                    UPDATE derived_artifacts
                    SET artifact_type=?,
                        relative_path=?,
                        artifact_path=?,
                        legacy_path=COALESCE(legacy_path, ?),
                        size_bytes=?,
                        updated_at=CURRENT_TIMESTAMP
                    WHERE artifact_id=?
                    """,
                    (
                        artifact_type,
                        new_relative,
                        new_relative,
                        source,
                        size_bytes,
                        row["artifact_id"],
                    ),
                )
        conn.execute(
            "UPDATE library_roots SET sidecar_path=? WHERE sidecar_path<>?",
            (str(settings.derived_dir), str(settings.derived_dir)),
        )
    return {"copied": copied, "skipped": skipped}


def cleanup_legacy_video_proxies(settings: Settings, conn) -> LegacyVideoProxyCleanupResult:
    legacy_dir = settings.derived_dir / "video_proxies"
    candidates = orphan_video_proxy_files(settings, conn)
    bytes_total = 0
    deleted = 0
    for path in candidates:
        try:
            bytes_total += path.stat().st_size
            path.unlink()
            deleted += 1
        except OSError:
            continue
        _prune_empty_parents(path.parent, stop_at=legacy_dir)
    return {"deleted_files": deleted, "deleted_bytes": bytes_total}


def legacy_video_proxy_stats(settings: Settings, conn) -> tuple[int, int]:
    files = 0
    bytes_total = 0
    for item in orphan_video_proxy_files(settings, conn):
        files += 1
        try:
            bytes_total += item.stat().st_size
        except OSError:
            pass
    return files, bytes_total


def orphan_video_proxy_files(settings: Settings, conn, *, limit: int | None = None) -> list[Path]:
    proxy_dir = settings.derived_dir / "video_proxies"
    if not proxy_dir.exists():
        return []
    referenced = _referenced_video_proxy_paths(conn)
    files: list[Path] = []
    for item in sorted(proxy_dir.rglob("*")):
        if not item.is_file():
            continue
        try:
            relative = item.resolve().relative_to(settings.derived_dir.resolve()).as_posix()
        except ValueError:
            continue
        if relative in referenced:
            continue
        files.append(item)
        if limit is not None and len(files) >= limit:
            break
    return files


def _referenced_video_proxy_paths(conn) -> set[str]:
    rows = conn.execute(
        """
        SELECT COALESCE(artifact_path, relative_path) AS artifact_path
        FROM derived_artifacts
        WHERE artifact_type='video_proxy'
        """
    ).fetchall()
    return {str(row["artifact_path"] or "").replace("\\", "/").lstrip("/") for row in rows if row["artifact_path"]}


def _prune_empty_parents(path: Path, *, stop_at: Path) -> None:
    stop = stop_at.resolve()
    current = path
    while True:
        try:
            resolved = current.resolve()
            if resolved == stop or stop not in resolved.parents:
                return
            current.rmdir()
        except OSError:
            return
        current = current.parent


def database_stats(settings: Settings, conn) -> DatabaseStatsDto:
    page_count = int(conn.execute("PRAGMA page_count").fetchone()["page_count"] or 0)
    freelist_count = int(conn.execute("PRAGMA freelist_count").fetchone()["freelist_count"] or 0)
    page_size = int(conn.execute("PRAGMA page_size").fetchone()["page_size"] or 0)
    wal_path = settings.db_path.with_suffix(settings.db_path.suffix + "-wal")
    shm_path = settings.db_path.with_suffix(settings.db_path.suffix + "-shm")
    return {
        "db_bytes": settings.db_path.stat().st_size if settings.db_path.exists() else 0,
        "wal_bytes": wal_path.stat().st_size if wal_path.exists() else 0,
        "shm_bytes": shm_path.stat().st_size if shm_path.exists() else 0,
        "page_count": page_count,
        "freelist_count": freelist_count,
        "page_size": page_size,
        "estimated_pages_bytes": page_count * page_size,
        "free_pages_bytes": freelist_count * page_size,
    }


def job_item_stats(conn) -> JobItemStatsDto:
    rows = rows_to_dicts(
        conn.execute(
            """
            SELECT stage, status, COUNT(*) AS count
            FROM job_items
            GROUP BY stage, status
            ORDER BY count DESC
            """
        ).fetchall()
    )
    total = sum(int(row["count"] or 0) for row in rows)
    return {"total": total, "by_stage_status": rows}


def _json_dict(value: str | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}
