from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from backend.app.core.path_utils import canonical_artifact_type
from backend.app.domains.jobs.runtime.status import (
    ACTIVE_ITEM_STATUSES,
    ACTIVE_JOB_STATUSES,
    TERMINAL_ITEM_STATUSES,
    TERMINAL_JOB_STATUSES,
)
from backend.app.domains.storage.storage_artifact_readiness import (
    EXPORTABLE_ARTIFACT_TYPES,
    derived_file_exists,
    orphan_derived_files,
)
from backend.app.domains.storage.storage_health import storage_reconcile


JSON_FIELD_CHECKS = {
    "archive_package_plans": ("payload_json", "readiness_json", "totals_json"),
    "cleanup_plans": ("payload_json", "types_json"),
    "job_items": ("source_json", "diagnostic_json"),
    "job_events": ("payload_json",),
    "jobs": ("scope_json", "options_json", "progress_json", "retry_policy_json"),
    "segments": ("locator_json",),
}
STATUS_FIELD_CHECKS = {
    ("jobs", "status"): ACTIVE_JOB_STATUSES | TERMINAL_JOB_STATUSES,
    ("job_items", "status"): ACTIVE_ITEM_STATUSES | TERMINAL_ITEM_STATUSES,
}


def expire_transient_plans(conn, *, now: datetime | None = None) -> dict[str, int]:
    timestamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M:%S")
    cleanup = conn.execute(
        """
        UPDATE cleanup_plans
        SET status='expired', finished_at=CURRENT_TIMESTAMP
        WHERE status='pending' AND expires_at < ?
        """,
        (timestamp,),
    ).rowcount
    preflight = conn.execute(
        """
        UPDATE import_preflight_plans
        SET status='expired', finished_at=CURRENT_TIMESTAMP
        WHERE status='pending' AND expires_at < ?
        """,
        (timestamp,),
    ).rowcount
    return {"cleanup_plans": int(cleanup or 0), "import_preflight_plans": int(preflight or 0)}


def export_readiness_report(settings, conn, vector_store, *, qdrant_collection: str) -> dict[str, Any]:
    db = _database_checks(conn)
    artifact = _artifact_checks(settings, conn)
    transient = _transient_plan_counts(conn)
    indexes = _index_checks(conn)
    qdrant = _qdrant_checks(conn, vector_store, qdrant_collection=qdrant_collection)
    problems: list[str] = []
    if db["integrity_check"] != "ok" or db["foreign_key_issues"]:
        problems.append("database_integrity")
    if artifact["missing_files"] or artifact["unknown_types"] or artifact["stale_files"]:
        problems.append("derived_artifacts")
    if artifact["orphan_files"]:
        problems.append("orphan_derived_files")
    if transient["pending_cleanup_plans"] or transient["pending_import_preflight_plans"]:
        problems.append("pending_transient_plans")
    if indexes["duplicate_root_relative_indexes"]:
        problems.append("duplicate_asset_indexes")
    if qdrant["list_error"] or qdrant["count_mismatches"]:
        problems.append("qdrant_snapshot")
    status = "ok" if not problems else ("error" if "database_integrity" in problems else "warning")
    return {
        "status": status,
        "problems": problems,
        "database": db,
        "artifacts": artifact,
        "transient_plans": transient,
        "indexes": indexes,
        "qdrant": qdrant,
    }


def _database_checks(conn) -> dict[str, Any]:
    integrity = conn.execute("PRAGMA quick_check(1)").fetchone()
    fk_rows = conn.execute("PRAGMA foreign_key_check").fetchall()
    integrity_value = "unknown"
    if integrity:
        integrity_value = str(next(iter(dict(integrity).values())) if isinstance(integrity, dict) else integrity[0])
    return {
        "integrity_check": integrity_value,
        "integrity_check_mode": "quick_check",
        "foreign_key_issues": len(fk_rows),
    }


def database_consistency_checks(conn) -> dict[str, Any]:
    database = _database_checks(conn)
    terminal_items = _terminal_job_item_checks(conn)
    path_case = _path_case_checks(conn)
    json_validity = _json_validity_checks(conn)
    status_values = _status_value_checks(conn)
    job_counts = _job_count_checks(conn)
    job_item_identities = _job_item_identity_checks(conn)
    problems: list[str] = []
    if database["integrity_check"] != "ok" or database["foreign_key_issues"]:
        problems.append("database_integrity")
    if terminal_items["non_terminal_items"]:
        problems.append("terminal_job_items")
    if path_case["root_path_duplicates"] or path_case["asset_relative_path_duplicates"]:
        problems.append("path_case_duplicates")
    if json_validity["invalid_fields"]:
        problems.append("invalid_json")
    if status_values["unknown_values"]:
        problems.append("unknown_status_values")
    if job_counts["invalid_jobs"]:
        problems.append("job_count_invariants")
    if (
        job_item_identities["missing_identities"]
        or job_item_identities["duplicate_asset_identities"]
        or job_item_identities["duplicate_path_identities"]
        or job_item_identities["missing_guards"]
    ):
        problems.append("job_item_identities")
    return {
        "status": "ok" if not problems else "error",
        "problems": problems,
        "database": database,
        "terminal_job_items": terminal_items,
        "path_case": path_case,
        "json_validity": json_validity,
        "status_values": status_values,
        "job_counts": job_counts,
        "job_item_identities": job_item_identities,
    }


def _job_item_identity_checks(conn) -> dict[str, Any]:
    rows = conn.execute(
        """
        SELECT item_id, job_id, stage, status
        FROM job_items
        WHERE asset_id IS NULL AND COALESCE(relative_path, '')=''
        ORDER BY created_at, item_id
        LIMIT 10
        """
    ).fetchall()
    count = conn.execute(
        "SELECT COUNT(*) AS count FROM job_items WHERE asset_id IS NULL AND COALESCE(relative_path, '')=''"
    ).fetchone()["count"]
    duplicate_assets = _duplicate_job_item_identities(conn, "asset_id")
    duplicate_paths = _duplicate_job_item_identities(conn, "relative_path")
    required_guards = {
        "trg_job_items_preserve_detached_asset_identity",
        "trg_job_items_require_identity_insert",
        "trg_job_items_require_identity_update",
        "uidx_job_items_identity_asset",
        "uidx_job_items_identity_path",
    }
    present_guards = {
        str(row["name"])
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE name IN (?, ?, ?, ?, ?)",
            tuple(sorted(required_guards)),
        ).fetchall()
    }
    return {
        "missing_identities": int(count or 0),
        "samples": [dict(row) for row in rows],
        "duplicate_asset_identities": duplicate_assets["count"],
        "duplicate_asset_samples": duplicate_assets["samples"],
        "duplicate_path_identities": duplicate_paths["count"],
        "duplicate_path_samples": duplicate_paths["samples"],
        "missing_guards": sorted(required_guards - present_guards),
    }


def _job_count_checks(conn) -> dict[str, Any]:
    terminal_statuses = tuple(sorted(TERMINAL_JOB_STATUSES))
    placeholders = ",".join("?" for _ in terminal_statuses)
    invalid_predicate = """
        (
          total_items < 0 OR processed_items < 0 OR success_items < 0
          OR failed_items < 0 OR skipped_items < 0
          OR processed_items > total_items
          OR processed_items <> success_items + failed_items + skipped_items
        )
    """
    count = conn.execute(
        f"SELECT COUNT(*) AS count FROM jobs WHERE status IN ({placeholders}) AND {invalid_predicate}",
        terminal_statuses,
    ).fetchone()["count"]
    samples = conn.execute(
        f"""
        SELECT job_id, job_kind, status, total_items, processed_items,
               success_items, failed_items, skipped_items
        FROM jobs
        WHERE status IN ({placeholders}) AND {invalid_predicate}
        ORDER BY datetime(COALESCE(finished_at, created_at)) DESC, job_id
        LIMIT 10
        """,
        terminal_statuses,
    ).fetchall()
    return {"invalid_jobs": int(count or 0), "samples": [dict(row) for row in samples]}


def _duplicate_job_item_identities(conn, column: str) -> dict[str, Any]:
    if column not in {"asset_id", "relative_path"}:
        raise ValueError(f"unsupported job item identity column: {column}")
    grouped_sql = f"""
        SELECT job_id, stage, {column}, COUNT(*) AS count
        FROM job_items
        WHERE {column} IS NOT NULL
        GROUP BY job_id, stage, {column}
        HAVING COUNT(*) > 1
    """
    count = conn.execute(f"SELECT COUNT(*) AS count FROM ({grouped_sql})").fetchone()["count"]
    samples = conn.execute(f"{grouped_sql} ORDER BY count DESC, job_id, stage, {column} LIMIT 10").fetchall()
    return {"count": int(count or 0), "samples": [dict(row) for row in samples]}


def _terminal_job_item_checks(conn) -> dict[str, Any]:
    job_statuses = tuple(sorted(TERMINAL_JOB_STATUSES))
    active_item_statuses = tuple(sorted(ACTIVE_ITEM_STATUSES))
    job_placeholders = ",".join("?" for _ in job_statuses)
    item_placeholders = ",".join("?" for _ in active_item_statuses)
    params = [*job_statuses, *active_item_statuses]
    rows = conn.execute(
        f"""
        SELECT j.status AS job_status, i.status AS item_status, COUNT(*) AS count
        FROM job_items i
        JOIN jobs j ON j.job_id=i.job_id
        WHERE j.status IN ({job_placeholders})
          AND i.status IN ({item_placeholders})
        GROUP BY j.status, i.status
        ORDER BY count DESC, j.status, i.status
        """,
        params,
    ).fetchall()
    samples = conn.execute(
        f"""
        SELECT j.job_id, j.job_kind, j.status AS job_status, j.phase,
               i.item_id, i.stage, i.status AS item_status,
               i.asset_id, i.relative_path, i.started_at, i.finished_at
        FROM job_items i
        JOIN jobs j ON j.job_id=i.job_id
        WHERE j.status IN ({job_placeholders})
          AND i.status IN ({item_placeholders})
        ORDER BY datetime(COALESCE(j.finished_at, j.created_at)) DESC, j.job_id, i.item_id
        LIMIT 10
        """,
        params,
    ).fetchall()
    by_status = [dict(row) for row in rows]
    return {
        "non_terminal_items": sum(int(row["count"] or 0) for row in by_status),
        "by_status": by_status,
        "samples": [dict(row) for row in samples],
    }


def _path_case_checks(conn) -> dict[str, Any]:
    root_rows = conn.execute(
        """
        SELECT lower(root_path) AS normalized_path, COUNT(*) AS count,
               group_concat(root_id) AS root_ids
        FROM library_roots
        GROUP BY lower(root_path)
        HAVING COUNT(*) > 1
        ORDER BY count DESC, normalized_path
        LIMIT 10
        """
    ).fetchall()
    asset_rows = conn.execute(
        """
        SELECT root_id, lower(relative_path) AS normalized_path, COUNT(*) AS count,
               group_concat(asset_id) AS asset_ids
        FROM assets
        GROUP BY root_id, lower(relative_path)
        HAVING COUNT(*) > 1
        ORDER BY count DESC, root_id, normalized_path
        LIMIT 10
        """
    ).fetchall()
    return {
        "root_path_duplicates": [dict(row) for row in root_rows],
        "asset_relative_path_duplicates": [dict(row) for row in asset_rows],
    }


def _json_validity_checks(conn) -> dict[str, Any]:
    try:
        conn.execute("SELECT json_valid('{}')").fetchone()
    except Exception:
        return {"json1_available": False, "invalid_fields": []}
    invalid_fields: list[dict[str, Any]] = []
    for table, columns in JSON_FIELD_CHECKS.items():
        if not _table_exists(conn, table):
            continue
        table_columns = _table_columns(conn, table)
        for column in columns:
            if column not in table_columns:
                continue
            row = conn.execute(
                f"""
                SELECT COUNT(*) AS invalid_count
                FROM {table}
                WHERE {column} IS NOT NULL
                  AND {column}<>''
                  AND json_valid({column})=0
                """
            ).fetchone()
            invalid_count = int(row["invalid_count"] or 0)
            if invalid_count:
                invalid_fields.append({"table": table, "column": column, "invalid_count": invalid_count})
    return {"json1_available": True, "invalid_fields": invalid_fields}


def _status_value_checks(conn) -> dict[str, Any]:
    unknown_values: list[dict[str, Any]] = []
    for (table, column), allowed_values in STATUS_FIELD_CHECKS.items():
        if not _table_exists(conn, table) or column not in _table_columns(conn, table):
            continue
        rows = conn.execute(
            f"""
            SELECT {column} AS value, COUNT(*) AS count
            FROM {table}
            GROUP BY {column}
            ORDER BY count DESC, value
            """
        ).fetchall()
        for row in rows:
            value = str(row["value"] or "")
            if value not in allowed_values:
                unknown_values.append({"table": table, "column": column, "value": value, "count": int(row["count"] or 0)})
    return {"unknown_values": unknown_values}


def _table_exists(conn, table: str) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())


def _table_columns(conn, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _artifact_checks(settings, conn) -> dict[str, Any]:
    derived_root = settings.derived_dir.resolve()
    derived_root_text = str(derived_root)
    rows = conn.execute(
        """
        SELECT d.artifact_id, d.asset_id, d.artifact_type,
               COALESCE(d.artifact_path, d.relative_path) AS artifact_path,
               d.source_content_signature, d.size_bytes,
               a.content_signature AS current_content_signature
        FROM derived_artifacts d
        LEFT JOIN assets a ON a.asset_id=d.asset_id
        """
    ).fetchall()
    referenced: set[str] = set()
    missing_files = 0
    stale_files = 0
    missing_samples: list[str] = []
    stale_samples: list[str] = []
    type_counts: dict[str, int] = {}
    unknown_types: set[str] = set()
    for row in rows:
        artifact_type = str(row["artifact_type"] or "")
        canonical = canonical_artifact_type(artifact_type)
        type_counts[canonical] = type_counts.get(canonical, 0) + 1
        if canonical not in EXPORTABLE_ARTIFACT_TYPES:
            unknown_types.add(artifact_type)
        relative = str(row["artifact_path"] or "").replace("\\", "/").lstrip("/")
        if relative:
            referenced.add(relative)
            if not derived_file_exists(derived_root_text, relative):
                missing_files += 1
                if len(missing_samples) < 10:
                    missing_samples.append(relative)
        source_signature = row.get("source_content_signature")
        current_signature = row.get("current_content_signature")
        if source_signature and current_signature and source_signature != current_signature:
            stale_files += 1
            if len(stale_samples) < 10:
                stale_samples.append(relative or str(row["artifact_id"]))
    orphan_files, orphan_bytes, orphan_samples = orphan_derived_files(derived_root, referenced)
    return {
        "artifacts": len(rows),
        "type_counts": dict(sorted(type_counts.items())),
        "unknown_types": sorted(unknown_types),
        "missing_files": missing_files,
        "missing_file_samples": missing_samples,
        "stale_files": stale_files,
        "stale_file_samples": stale_samples,
        "orphan_files": orphan_files,
        "orphan_bytes": orphan_bytes,
        "orphan_samples": orphan_samples,
    }


def _transient_plan_counts(conn) -> dict[str, int]:
    cleanup = _status_counts(conn, "cleanup_plans")
    preflight = _status_counts(conn, "import_preflight_plans")
    return {
        "pending_cleanup_plans": cleanup.get("pending", 0),
        "expired_cleanup_plans": cleanup.get("expired", 0),
        "pending_import_preflight_plans": preflight.get("pending", 0),
        "expired_import_preflight_plans": preflight.get("expired", 0),
    }


def _status_counts(conn, table: str) -> dict[str, int]:
    rows = conn.execute(f"SELECT status, COUNT(*) AS count FROM {table} GROUP BY status").fetchall()
    return {str(row["status"]): int(row["count"] or 0) for row in rows}


def _index_checks(conn) -> dict[str, Any]:
    names = {
        row["name"]
        for row in conn.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type='index' AND tbl_name='assets'
            """
        ).fetchall()
    }
    duplicates = sorted(names.intersection({"idx_assets_root_path", "idx_assets_root_relative"}))
    return {"duplicate_root_relative_indexes": duplicates}


def _qdrant_checks(conn, vector_store, *, qdrant_collection: str) -> dict[str, Any]:
    reconcile = storage_reconcile(conn, vector_store, qdrant_collection=qdrant_collection, verify_vectors=False)
    mismatches: dict[str, dict[str, int | None]] = {}
    sqlite_active = {
        row["qdrant_collection"]: int(row["count"] or 0)
        for row in reconcile.get("sqlite_embeddings", [])
        if row.get("status") == "active"
    }
    for collection, sqlite_count in sqlite_active.items():
        qdrant_count = reconcile.get("qdrant_collection_counts", {}).get(collection)
        if qdrant_count is None:
            continue
        if int(qdrant_count) != sqlite_count:
            mismatches[collection] = {"sqlite": sqlite_count, "qdrant": int(qdrant_count)}
    return {
        "list_error": reconcile.get("qdrant_list_error"),
        "collections": reconcile.get("qdrant_collections", []),
        "orphan_collections": reconcile.get("orphan_collections", []),
        "orphan_point_estimates": reconcile.get("orphan_point_estimates", {}),
        "count_mismatches": mismatches,
    }


__all__ = ["database_consistency_checks", "expire_transient_plans", "export_readiness_report"]
