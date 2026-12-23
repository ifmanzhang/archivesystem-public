from __future__ import annotations

import json
import sqlite3
from typing import Any

from .migration_utils import table_exists
from .schema_jobs import LEGACY_JOB_SCHEMA
from .transactions import transaction


LEGACY_RUNTIME_JOB_KINDS = (
    "scan",
    "metadata",
    "thumbnail",
    "embedding",
    "video",
    "image_cluster",
)
ROLLBACK_PROVENANCE_SOURCE = "canonical-job-runtime-rollback"
ROLLBACK_PROVENANCE_VERSION = 1
_LEGACY_JOB_STATUS = {"queued": "created", "expired": "cancelled", "blocked": "failed"}
_LEGACY_ITEM_STATUS = {"succeeded": "done", "ignored": "skipped", "resolved": "skipped"}
_ROLLBACK_PROVENANCE_TRIGGER_SCHEMA = f"""
CREATE TRIGGER IF NOT EXISTS trg_scan_jobs_preserve_rollback_provenance
AFTER UPDATE OF progress_json ON scan_jobs
FOR EACH ROW
WHEN json_extract(
       OLD.progress_json,
       '$._canonical_rollback._provenance.source'
     ) = '{ROLLBACK_PROVENANCE_SOURCE}'
  AND CASE
        WHEN NEW.progress_json IS NULL OR json_valid(NEW.progress_json)=0 THEN 1
        ELSE json_type(NEW.progress_json, '$._canonical_rollback') IS NULL
      END
BEGIN
  UPDATE scan_jobs
  SET progress_json=json_set(
        CASE
          WHEN json_valid(NEW.progress_json)=1 AND json_type(NEW.progress_json)='object'
            THEN NEW.progress_json
          ELSE '{{}}'
        END,
        '$._canonical_rollback',
        json(json_extract(OLD.progress_json, '$._canonical_rollback'))
      )
  WHERE job_id=NEW.job_id;
END;

CREATE TRIGGER IF NOT EXISTS trg_scan_job_items_preserve_rollback_provenance
AFTER UPDATE OF diagnostic_json ON scan_job_items
FOR EACH ROW
WHEN json_extract(
       OLD.diagnostic_json,
       '$._canonical_rollback._provenance.source'
     ) = '{ROLLBACK_PROVENANCE_SOURCE}'
  AND CASE
        WHEN NEW.diagnostic_json IS NULL OR json_valid(NEW.diagnostic_json)=0 THEN 1
        ELSE json_type(NEW.diagnostic_json, '$._canonical_rollback') IS NULL
      END
BEGIN
  UPDATE scan_job_items
  SET diagnostic_json=json_set(
        CASE
          WHEN json_valid(NEW.diagnostic_json)=1 AND json_type(NEW.diagnostic_json)='object'
            THEN NEW.diagnostic_json
          ELSE '{{}}'
        END,
        '$._canonical_rollback',
        json(json_extract(OLD.diagnostic_json, '$._canonical_rollback'))
      )
  WHERE item_id=NEW.item_id;
END;

CREATE TRIGGER IF NOT EXISTS trg_job_lifecycle_events_preserve_rollback_provenance
AFTER UPDATE OF diagnostic_json ON job_lifecycle_events
FOR EACH ROW
WHEN json_extract(
       OLD.diagnostic_json,
       '$._canonical_rollback._provenance.source'
     ) = '{ROLLBACK_PROVENANCE_SOURCE}'
  AND CASE
        WHEN NEW.diagnostic_json IS NULL OR json_valid(NEW.diagnostic_json)=0 THEN 1
        ELSE json_type(NEW.diagnostic_json, '$._canonical_rollback') IS NULL
      END
BEGIN
  UPDATE job_lifecycle_events
  SET diagnostic_json=json_set(
        CASE
          WHEN json_valid(NEW.diagnostic_json)=1 AND json_type(NEW.diagnostic_json)='object'
            THEN NEW.diagnostic_json
          ELSE '{{}}'
        END,
        '$._canonical_rollback',
        json(json_extract(OLD.diagnostic_json, '$._canonical_rollback'))
      )
  WHERE event_id=NEW.event_id;
END;
"""


def restore_legacy_job_tables(conn: sqlite3.Connection) -> dict[str, int]:
    """Recreate a legacy-readable scan history from canonical rows.

    Run this offline before starting a pre-single-track application build. The
    canonical tables remain intact as the lossless source of fields the legacy
    schema cannot represent. Removing migration ledger versions makes the next
    current build re-run merge/parity/retirement atomically.
    """
    with transaction(conn, mode="IMMEDIATE"):
        _create_legacy_tables(conn)
        _require_empty_legacy_tables(conn)
        stats = _copy_jobs(conn)
        stats["items"] = _copy_items(conn)
        stats["events"] = _copy_events(conn)
        if table_exists(conn, "schema_migrations"):
            conn.execute("DELETE FROM schema_migrations WHERE version IN (59001, 59002)")
        return stats


def _create_legacy_tables(conn: sqlite3.Connection) -> None:
    _execute_script(conn, LEGACY_JOB_SCHEMA)
    _execute_script(conn, _ROLLBACK_PROVENANCE_TRIGGER_SCHEMA)


def _execute_script(conn: sqlite3.Connection, source: str) -> None:
    statement = ""
    for line in source.splitlines():
        statement += f"{line}\n"
        if sqlite3.complete_statement(statement):
            sql = statement.strip()
            if sql:
                conn.execute(sql)
            statement = ""
    if statement.strip():
        raise RuntimeError("incomplete legacy job schema statement")


def _require_empty_legacy_tables(conn: sqlite3.Connection) -> None:
    for table in ("scan_jobs", "scan_job_items", "job_lifecycle_events"):
        count = int(conn.execute(f"SELECT COUNT(*) AS count FROM {table}").fetchone()["count"] or 0)
        if count:
            raise RuntimeError(f"refusing to overwrite non-empty rollback table {table}")


def _copy_jobs(conn: sqlite3.Connection) -> dict[str, int]:
    placeholders = ",".join("?" for _ in LEGACY_RUNTIME_JOB_KINDS)
    rows = conn.execute(
        f"SELECT * FROM jobs WHERE job_kind IN ({placeholders}) ORDER BY created_at, job_id",
        LEGACY_RUNTIME_JOB_KINDS,
    ).fetchall()
    copied = 0
    skipped = 0
    for row in rows:
        root_id = _text(row["root_id"])
        if not root_id:
            skipped += 1
            continue
        progress = _json_object(row["progress_json"])
        legacy = progress.get("_legacy") if isinstance(progress.get("_legacy"), dict) else {}
        legacy_status = _LEGACY_JOB_STATUS.get(str(row["status"]), row["status"])
        created_assets = int(legacy.get("created_assets") or 0)
        updated_assets = int(legacy.get("updated_assets") or row["success_items"] or 0)
        legacy_processed = _legacy_processed_items(row, progress)
        progress["_canonical_rollback"] = {
            "_provenance": {
                "source": ROLLBACK_PROVENANCE_SOURCE,
                "version": ROLLBACK_PROVENANCE_VERSION,
                "entity": "job",
                "entity_id": row["job_id"],
            },
            "_legacy_snapshot": {
                "status": legacy_status,
                "scan_phase": row["phase"],
                "total_files": row["total_items"],
                "processed_files": legacy_processed,
                "created_assets": created_assets,
                "updated_assets": updated_assets,
                "skipped_files": row["skipped_items"],
                "failed_files": row["failed_items"],
                "progress_json": _json(progress),
                "paused_at": row["paused_at"],
                "last_heartbeat_at": row["last_heartbeat_at"],
                "error_message": row["error_message"],
                "started_at": row["started_at"],
                "finished_at": row["finished_at"],
            },
            "job_status": row["status"],
            "asset_id": row["asset_id"],
            "folder_path": row["folder_path"],
            "scope_json": row["scope_json"],
            "options_json": row["options_json"],
            "retry_of_job_id": row["retry_of_job_id"],
            "attempt_index": row["attempt_index"],
            "retry_policy_json": row["retry_policy_json"],
            "error_code": row["error_code"],
            "failure_category": row["failure_category"],
            "severity": row["severity"],
            "retryable": row["retryable"],
            "requires_user_action": row["requires_user_action"],
            "report_path": row["report_path"],
            "result_path": row["result_path"],
        }
        conn.execute(
            """
            INSERT INTO scan_jobs(
              job_id, root_id, job_type, status, scan_phase,
              total_files, processed_files, created_assets, updated_assets,
              skipped_files, failed_files, progress_json, paused_at,
              last_heartbeat_at, error_message, created_at, started_at, finished_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["job_id"],
                root_id,
                row["job_kind"],
                legacy_status,
                row["phase"],
                row["total_items"],
                legacy_processed,
                created_assets,
                updated_assets,
                row["skipped_items"],
                row["failed_items"],
                _json(progress),
                row["paused_at"],
                row["last_heartbeat_at"],
                row["error_message"],
                row["created_at"],
                row["started_at"],
                row["finished_at"],
            ),
        )
        copied += 1
    return {"jobs": copied, "items": 0, "events": 0, "skipped_jobs": skipped}


def _legacy_processed_items(row, progress: dict[str, Any]) -> int:
    processed = int(row["processed_items"] or 0)
    if row["job_kind"] == "scan":
        return max(0, processed - int(row["skipped_items"] or 0))
    if row["job_kind"] == "image_cluster":
        try:
            return max(0, int(progress.get("vector_images")))
        except (TypeError, ValueError):
            return max(0, processed - int(progress.get("missing_vectors") or 0))
    return processed


def _copy_items(conn: sqlite3.Connection) -> int:
    placeholders = ",".join("?" for _ in LEGACY_RUNTIME_JOB_KINDS)
    rows = conn.execute(
        f"""
        SELECT i.*
        FROM job_items i
        JOIN jobs j ON j.job_id=i.job_id
        WHERE j.job_kind IN ({placeholders})
          AND j.root_id IS NOT NULL
        ORDER BY i.created_at, i.item_id
        """,
        LEGACY_RUNTIME_JOB_KINDS,
    ).fetchall()
    for row in rows:
        diagnostic = _json_object(row["diagnostic_json"])
        legacy_status = _LEGACY_ITEM_STATUS.get(str(row["status"]), row["status"])
        diagnostic["_canonical_rollback"] = {
            "_provenance": {
                "source": ROLLBACK_PROVENANCE_SOURCE,
                "version": ROLLBACK_PROVENANCE_VERSION,
                "entity": "item",
                "entity_id": row["item_id"],
            },
            "_legacy_snapshot": {
                "status": legacy_status,
                "total_units": row["total_units"],
                "processed_units": row["processed_units"],
                "diagnostic_json": _json(diagnostic),
                "error_message": row["error_message"],
                "started_at": row["started_at"],
                "finished_at": row["finished_at"],
            },
            "item_status": row["status"],
            "source_json": row["source_json"],
            "attempt_index": row["attempt_index"],
            "bytes_total": row["bytes_total"],
            "bytes_processed": row["bytes_processed"],
            "error_code": row["error_code"],
            "failure_category": row["failure_category"],
            "severity": row["severity"],
            "retryable": row["retryable"],
            "requires_user_action": row["requires_user_action"],
        }
        conn.execute(
            """
            INSERT INTO scan_job_items(
              item_id, job_id, asset_id, relative_path, stage, status,
              total_units, processed_units, diagnostic_json, error_message,
              created_at, started_at, finished_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["item_id"],
                row["job_id"],
                row["asset_id"],
                row["relative_path"],
                row["stage"],
                legacy_status,
                row["total_units"],
                row["processed_units"],
                _json(diagnostic),
                row["error_message"],
                row["created_at"],
                row["started_at"],
                row["finished_at"],
            ),
        )
    return len(rows)


def _copy_events(conn: sqlite3.Connection) -> int:
    placeholders = ",".join("?" for _ in LEGACY_RUNTIME_JOB_KINDS)
    rows = conn.execute(
        f"""
        SELECT e.*, j.job_kind AS rollback_job_kind
        FROM job_events e
        JOIN jobs j ON j.job_id=e.job_id
        WHERE j.job_kind IN ({placeholders})
          AND j.root_id IS NOT NULL
          AND e.item_id IS NULL
        ORDER BY e.created_at, e.event_id
        """,
        LEGACY_RUNTIME_JOB_KINDS,
    ).fetchall()
    for row in rows:
        diagnostic = _json_object(row["payload_json"])
        legacy_previous_status = _legacy_event_status(row["previous_status"])
        legacy_next_status = _legacy_event_status(row["next_status"])
        diagnostic["_canonical_rollback"] = {
            "_provenance": {
                "source": ROLLBACK_PROVENANCE_SOURCE,
                "version": ROLLBACK_PROVENANCE_VERSION,
                "entity": "event",
                "entity_id": row["event_id"],
            },
            "_legacy_snapshot": {
                "action": row["event_type"],
                "previous_status": legacy_previous_status,
                "next_status": legacy_next_status,
                "safe_boundary": row["safe_boundary"],
                "diagnostic_json": _json(diagnostic),
            },
            "event_type": row["event_type"],
            "previous_status": row["previous_status"],
            "next_status": row["next_status"],
            "actor": row["actor"],
            "safe_boundary": row["safe_boundary"],
            "payload_json": row["payload_json"],
        }
        conn.execute(
            """
            INSERT INTO job_lifecycle_events(
              event_id, job_kind, job_id, action, previous_status,
              next_status, safe_boundary, diagnostic_json, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["event_id"],
                row["rollback_job_kind"],
                row["job_id"],
                row["event_type"],
                legacy_previous_status,
                legacy_next_status,
                row["safe_boundary"],
                _json(diagnostic),
                row["created_at"],
            ),
        )
    return len(rows)


def _legacy_event_status(value: Any) -> Any:
    return _LEGACY_JOB_STATUS.get(str(value), value) if value is not None else None


def _json_object(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    if not value:
        return {}
    try:
        decoded = json.loads(str(value))
    except (TypeError, ValueError):
        return {"_canonical_rollback_raw": str(value)}
    return decoded if isinstance(decoded, dict) else {"_canonical_rollback_value": decoded}


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if text else None


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


__all__ = [
    "LEGACY_RUNTIME_JOB_KINDS",
    "ROLLBACK_PROVENANCE_SOURCE",
    "ROLLBACK_PROVENANCE_VERSION",
    "restore_legacy_job_tables",
]
