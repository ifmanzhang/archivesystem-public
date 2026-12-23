from __future__ import annotations

import json
from typing import Any, Callable

from backend.app.core.config import Settings
from backend.app.infrastructure.sqlite.database import rows_to_dicts
from backend.app.maintenance.coverage import mark_coverage_snapshots_stale
from backend.app.dtos.storage import (
    StorageCleanupArtifact,
    StorageCleanupAuditCountsDto,
    StorageCleanupAuditDto,
    StorageCleanupEmbedding,
    StorageCleanupExecuteResult,
    StorageCleanupFailure,
    StorageCleanupJob,
    StorageCleanupPayload,
    StorageCleanupPlanDto,
)
from backend.app.core.errors import NotFoundError
from backend.app.core.ids import new_id
from backend.app.core.path_utils import normalize_folder_path
from backend.app.domains.jobs.runtime.status import PROCESSING_JOB_KINDS, TERMINAL_JOB_STATUSES
from backend.app.domains.jobs.plan_runtime import failed_item_from_error, finish_plan_runtime_job, start_plan_runtime_job
from backend.app.domains.storage.storage_cleanup_execution import execute_cleanup_payload
from backend.app.domains.storage.storage_cleanup_planning import (
    cleanup_artifact_types,
    cleanup_asset_scope,
    cleanup_audit_counts,
    cleanup_plan_expires_at,
    cleanup_plan_hash,
    normalized_cleanup_types,
    video_keyframe_type_params,
    wants_video_keyframes,
)
from backend.app.domains.storage.storage_cleanup_review import cleanup_plan_review
from backend.app.infrastructure.sqlite.transactions import transaction


EnsureNoActiveJobs = Callable[[str | None], None]


def create_cleanup_plan(
    *,
    conn,
    root_id: str | None,
    folder_path: str | None,
    types: list[str],
    ensure_no_active_jobs: EnsureNoActiveJobs,
) -> StorageCleanupPlanDto:
    normalized_types = normalized_cleanup_types(types)
    if not normalized_types:
        raise ValueError("cleanup types are required")
    ensure_no_active_jobs(root_id)

    where_sql, params = cleanup_asset_scope(root_id, folder_path)
    assets = rows_to_dicts(
        conn.execute(
            f"""
            SELECT a.asset_id, a.root_id
            FROM assets a
            JOIN library_roots r ON r.root_id=a.root_id
            WHERE {where_sql}
            """,
            params,
        ).fetchall()
    )
    asset_ids = [row["asset_id"] for row in assets]
    artifacts: list[StorageCleanupArtifact] = []
    embeddings: list[StorageCleanupEmbedding] = []
    jobs: list[StorageCleanupJob] = []

    if asset_ids:
        placeholders = ",".join("?" for _ in asset_ids)
        artifact_types = cleanup_artifact_types(normalized_types)
        if artifact_types:
            type_placeholders = ",".join("?" for _ in artifact_types)
            artifacts = rows_to_dicts(
                conn.execute(
                    f"""
                    SELECT artifact_id, asset_id, artifact_type,
                           COALESCE(artifact_path, relative_path) AS artifact_path,
                           artifact_path AS stored_artifact_path,
                           size_bytes
                    FROM derived_artifacts
                    WHERE asset_id IN ({placeholders})
                      AND artifact_type IN ({type_placeholders})
                    ORDER BY artifact_id
                    """,
                    [*asset_ids, *artifact_types],
                ).fetchall()
            )
        if wants_video_keyframes(normalized_types):
            artifacts.extend(
                rows_to_dicts(
                    conn.execute(
                        f"""
                        SELECT artifact_id, asset_id, artifact_type,
                               COALESCE(artifact_path, relative_path) AS artifact_path,
                               artifact_path AS stored_artifact_path,
                               size_bytes
                        FROM derived_artifacts
                        WHERE asset_id IN ({placeholders})
                          AND (artifact_type=? OR artifact_type LIKE ?)
                        ORDER BY artifact_id
                        """,
                        [*asset_ids, *video_keyframe_type_params()],
                    ).fetchall()
                )
            )
        if "embeddings" in normalized_types:
            embeddings = rows_to_dicts(
                conn.execute(
                    f"""
                    SELECT embedding_id, asset_id, qdrant_collection
                    FROM embeddings
                    WHERE asset_id IN ({placeholders})
                      AND status IN ('active', 'missing_vector', 'delete_pending')
                    ORDER BY embedding_id
                    """,
                    asset_ids,
                ).fetchall()
            )

    if "scan_jobs" in normalized_types:
        terminal_statuses = tuple(sorted(TERMINAL_JOB_STATUSES))
        processing_kinds = tuple(sorted(PROCESSING_JOB_KINDS))
        job_clauses = [
            f"status IN ({','.join('?' for _ in terminal_statuses)})",
            f"job_kind IN ({','.join('?' for _ in processing_kinds)})",
        ]
        job_params: list[Any] = [*terminal_statuses, *processing_kinds]
        if root_id:
            job_clauses.append("root_id=?")
            job_params.append(root_id)
        jobs = rows_to_dicts(
            conn.execute(
                f"SELECT job_id, root_id, status FROM jobs WHERE {' AND '.join(job_clauses)} ORDER BY created_at ASC, job_id ASC",
                job_params,
            ).fetchall()
        )

    payload: StorageCleanupPayload = {
        "root_id": root_id,
        "folder_path": normalize_folder_path(folder_path),
        "types": normalized_types,
        "asset_ids": sorted(asset_ids),
        "artifacts": artifacts,
        "embeddings": embeddings,
        "scan_jobs": jobs,
    }
    plan_hash = cleanup_plan_hash(payload)
    plan_id = new_id()
    expires_at = cleanup_plan_expires_at()
    with transaction(conn):
        conn.execute(
            """
            INSERT INTO cleanup_plans(plan_id, plan_hash, status, root_id, folder_path, types_json, payload_json, expires_at)
            VALUES (?, ?, 'pending', ?, ?, ?, ?, ?)
            """,
            (plan_id, plan_hash, root_id, payload["folder_path"], json.dumps(normalized_types), json.dumps(payload), expires_at),
        )
        return cleanup_plan_response(conn, plan_id)


def execute_cleanup_plan(
    *,
    settings: Settings,
    vector_store: Any,
    conn,
    plan_id: str,
    plan_hash: str,
    ensure_no_active_jobs: EnsureNoActiveJobs,
) -> StorageCleanupExecuteResult:
    plan = conn.execute("SELECT * FROM cleanup_plans WHERE plan_id=?", (plan_id,)).fetchone()
    if not plan:
        raise NotFoundError("cleanup plan not found")
    if plan["plan_hash"] != plan_hash:
        raise ValueError("cleanup plan hash mismatch")
    if plan["status"] != "pending":
        raise ValueError("cleanup plan is not executable")
    expired = conn.execute("SELECT CURRENT_TIMESTAMP > ? AS expired", (plan["expires_at"],)).fetchone()["expired"]
    if expired:
        with transaction(conn):
            conn.execute("UPDATE cleanup_plans SET status='expired', finished_at=CURRENT_TIMESTAMP WHERE plan_id=?", (plan_id,))
        raise ValueError("cleanup plan expired")
    ensure_no_active_jobs(plan["root_id"])

    payload: StorageCleanupPayload = json.loads(plan["payload_json"])
    audit_id = new_id()
    with transaction(conn):
        conn.execute(
            """
            INSERT INTO cleanup_audit(audit_id, plan_id, root_id, folder_path, types_json, counts_json, status)
            VALUES (?, ?, ?, ?, ?, ?, 'executing')
            """,
            (audit_id, plan_id, plan["root_id"], plan["folder_path"], plan["types_json"], "{}"),
        )
        conn.execute("UPDATE cleanup_plans SET status='executing', started_at=CURRENT_TIMESTAMP WHERE plan_id=?", (plan_id,))
        start_plan_runtime_job(
            conn,
            job_id=plan_id,
            job_kind="storage_cleanup",
            phase="executing",
            root_id=plan["root_id"],
            folder_path=plan["folder_path"],
            scope={"plan_id": plan_id, "audit_id": audit_id},
            options={"types": json.loads(plan["types_json"])},
            progress={
                "artifact_files": len(payload.get("artifacts", [])),
                "embedding_points": len(payload.get("embeddings", [])),
                "scan_jobs": len(payload.get("scan_jobs", [])),
            },
        )

    try:
        deleted_bytes, deleted_artifacts, failures = execute_cleanup_payload(
            settings=settings,
            vector_store=vector_store,
            conn=conn,
            payload=payload,
            plan_root_id=plan["root_id"],
            plan_folder_path=plan["folder_path"],
        )
        embeddings = payload.get("embeddings", [])
        status = "failed" if failures else "completed"
        counts: StorageCleanupAuditCountsDto = cleanup_audit_counts(
            deleted_artifacts=deleted_artifacts,
            embeddings=len(embeddings),
            scan_jobs=len(payload.get("scan_jobs", [])),
            failures=failures,
        )
        with transaction(conn):
            conn.execute(
                """
                UPDATE cleanup_audit
                SET counts_json=?, bytes_deleted=?, status=?, error_message=?
                WHERE audit_id=?
                """,
                (json.dumps(counts), deleted_bytes, status, json.dumps(failures) if failures else None, audit_id),
            )
            conn.execute(
                "UPDATE cleanup_plans SET status=?, finished_at=CURRENT_TIMESTAMP, error_message=? WHERE plan_id=?",
                (status, json.dumps(failures) if failures else None, plan_id),
            )
            mark_coverage_snapshots_stale(
                conn,
                root_id=plan["root_id"],
                folder_path=plan["folder_path"],
                reason=f"cleanup:{status}",
            )
            finish_plan_runtime_job(
                conn,
                job_id=plan_id,
                status=status,
                phase=status,
                error_message=json.dumps(failures) if failures else None,
                failed_items=failures,
            )
            return {**cleanup_plan_response(conn, plan_id), "audit_id": audit_id, "failures": failures}
    except Exception as exc:
        # The payload executor may fail after opening an implicit transaction
        # while coordinating files or Qdrant. Discard that partial unit before
        # recording the durable plan/audit failure state.
        try:
            conn.rollback()
        except Exception as rollback_error:
            exc.add_note(f"Failed to discard partial cleanup work: {rollback_error!r}")
            raise exc from rollback_error
        try:
            with transaction(conn):
                conn.execute(
                    "UPDATE cleanup_audit SET status='failed', error_message=? WHERE audit_id=?",
                    (str(exc), audit_id),
                )
                conn.execute(
                    "UPDATE cleanup_plans SET status='failed', finished_at=CURRENT_TIMESTAMP, error_message=? WHERE plan_id=?",
                    (str(exc), plan_id),
                )
                finish_plan_runtime_job(
                    conn,
                    job_id=plan_id,
                    status="failed",
                    phase="failed",
                    error_message=str(exc),
                    failed_items=[failed_item_from_error(kind="storage_cleanup", item_id=plan_id, error=exc)],
                )
        except Exception as record_error:
            exc.add_note(f"Failed to persist cleanup failure state: {record_error!r}")
            raise exc from record_error
        raise


def cleanup_plan_response(conn, plan_id: str) -> StorageCleanupPlanDto:
    plan = conn.execute("SELECT * FROM cleanup_plans WHERE plan_id=?", (plan_id,)).fetchone()
    if not plan:
        raise NotFoundError("cleanup plan not found")
    payload = json.loads(plan["payload_json"])
    artifact_bytes = sum(int(item.get("size_bytes") or 0) for item in payload.get("artifacts", []))
    return {
        "plan_id": plan["plan_id"],
        "plan_hash": plan["plan_hash"],
        "status": plan["status"],
        "root_id": plan["root_id"],
        "folder_path": plan["folder_path"],
        "types": json.loads(plan["types_json"]),
        "expires_at": plan["expires_at"],
        "matched_assets": len(payload.get("asset_ids", [])),
        "artifact_files": len(payload.get("artifacts", [])),
        "artifact_bytes": artifact_bytes,
        "embedding_points": len(payload.get("embeddings", [])),
        "scan_jobs": len(payload.get("scan_jobs", [])),
        "will_delete_original_media": False,
        "error_message": plan["error_message"],
        **cleanup_plan_review(conn, plan_id),
    }
