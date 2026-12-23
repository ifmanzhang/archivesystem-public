from __future__ import annotations

import json
import sqlite3
from typing import Any

from .legacy_job_rollback import ROLLBACK_PROVENANCE_SOURCE, ROLLBACK_PROVENANCE_VERSION
from .migration_utils import table_exists


LEGACY_JOB_STATUSES = frozenset(
    {
        "created",
        "running",
        "pausing",
        "paused",
        "cancelling",
        "completed",
        "completed_with_errors",
        "failed",
        "cancelled",
    }
)
CANONICAL_JOB_STATUSES = frozenset(
    {
        "queued",
        "running",
        "pausing",
        "paused",
        "cancelling",
        "completed",
        "completed_with_errors",
        "failed",
        "cancelled",
        "expired",
        "blocked",
    }
)
LEGACY_ITEM_STATUSES = frozenset({"pending", "running", "done", "failed", "skipped", "cancelled"})
CANONICAL_ITEM_STATUSES = frozenset(
    {"pending", "running", "succeeded", "failed", "skipped", "cancelled", "ignored", "resolved"}
)

_JOB_STATUS_MAP = {"created": "queued"}
_ITEM_STATUS_MAP = {"done": "succeeded"}
_TERMINAL_ITEM_STATUS = {
    "completed": "succeeded",
    "completed_with_errors": "failed",
    "failed": "failed",
    "cancelled": "cancelled",
    "expired": "cancelled",
    "blocked": "failed",
}


def backfill_legacy_scan_jobs(conn: sqlite3.Connection) -> dict[str, Any]:
    """Merge pre-canonical scan history into the canonical runtime.

    Existing canonical rows are authoritative. Legacy rows only fill nullable
    canonical fields and missing logical items/events. Conflicting identity or
    unknown lifecycle values abort the surrounding numbered migration.
    """
    stats = _empty_stats()
    _validate_canonical_item_identities(conn)
    _ensure_lookup_indexes(conn)
    if not table_exists(conn, "scan_jobs"):
        return stats

    legacy_jobs = conn.execute("SELECT * FROM scan_jobs ORDER BY created_at, job_id").fetchall()
    has_items = table_exists(conn, "scan_job_items")
    has_events = table_exists(conn, "job_lifecycle_events")
    _validate_legacy_values(conn, legacy_jobs, has_items=has_items)
    stats["legacy_jobs"] = len(legacy_jobs)
    stats["legacy_items"] = _table_count(conn, "scan_job_items") if has_items else 0
    stats["legacy_events"] = _table_count(conn, "job_lifecycle_events") if has_events else 0

    _migrate_jobs(conn, legacy_jobs, stats)
    if has_items:
        item_cursor = conn.execute("SELECT * FROM scan_job_items ORDER BY created_at, item_id")
        try:
            _migrate_items(conn, item_cursor, stats)
        finally:
            item_cursor.close()
    if has_events:
        event_cursor = conn.execute("SELECT * FROM job_lifecycle_events ORDER BY created_at, event_id")
        try:
            _migrate_events(conn, event_cursor, stats)
        finally:
            event_cursor.close()
    return stats


def retire_legacy_scan_job_tables(conn: sqlite3.Connection) -> dict[str, Any]:
    """Verify the backfill and atomically remove the three legacy tables."""
    stats = {"retired_tables": 0, "verified_jobs": 0, "verified_items": 0, "verified_events": 0}
    if not table_exists(conn, "scan_jobs"):
        return stats

    parity = _validate_parity(conn)
    stats.update(parity)
    if table_exists(conn, "scan_job_items"):
        conn.execute("DROP TABLE scan_job_items")
        stats["retired_tables"] += 1
    if table_exists(conn, "job_lifecycle_events"):
        conn.execute("DROP TABLE job_lifecycle_events")
        stats["retired_tables"] += 1
    conn.execute("DROP TABLE scan_jobs")
    stats["retired_tables"] += 1
    return stats


def _empty_stats() -> dict[str, int]:
    return {
        "legacy_jobs": 0,
        "legacy_items": 0,
        "legacy_events": 0,
        "inserted_jobs": 0,
        "merged_jobs": 0,
        "merged_rollback_jobs": 0,
        "inserted_items": 0,
        "deduplicated_items": 0,
        "merged_rollback_items": 0,
        "inserted_events": 0,
        "deduplicated_events": 0,
        "merged_rollback_events": 0,
        "orphan_roots": 0,
        "orphan_assets": 0,
        "settled_items": 0,
    }


def _validate_legacy_values(conn, jobs, *, has_items: bool) -> None:
    for row in jobs:
        status = str(_value(row, "status", ""))
        if status not in LEGACY_JOB_STATUSES:
            raise ValueError(f"unknown legacy scan job status {status!r} for {row['job_id']}")
    if not has_items:
        return
    placeholders = ",".join("?" for _ in LEGACY_ITEM_STATUSES)
    unknown = conn.execute(
        f"SELECT item_id, status FROM scan_job_items WHERE status NOT IN ({placeholders}) LIMIT 1",
        tuple(sorted(LEGACY_ITEM_STATUSES)),
    ).fetchone()
    if unknown:
        raise ValueError(f"unknown legacy scan item status {unknown['status']!r} for {unknown['item_id']}")
    missing = conn.execute(
        "SELECT item_id FROM scan_job_items WHERE asset_id IS NULL AND (relative_path IS NULL OR relative_path='') LIMIT 1"
    ).fetchone()
    if missing:
        raise ValueError(f"legacy scan item has no logical identity: {missing['item_id']}")
    duplicate_asset = conn.execute(
        """
        SELECT job_id, stage, asset_id
        FROM scan_job_items
        WHERE asset_id IS NOT NULL
        GROUP BY job_id, stage, asset_id
        HAVING COUNT(*) > 1
        LIMIT 1
        """
    ).fetchone()
    if duplicate_asset:
        raise ValueError(f"duplicate legacy scan item logical identity: {dict(duplicate_asset)!r}")
    duplicate_path = conn.execute(
        """
        SELECT job_id, stage, relative_path
        FROM scan_job_items
        WHERE relative_path IS NOT NULL
        GROUP BY job_id, stage, relative_path
        HAVING COUNT(*) > 1
        LIMIT 1
        """
    ).fetchone()
    if duplicate_path:
        raise ValueError(f"duplicate legacy scan item logical identity: {dict(duplicate_path)!r}")


def _migrate_jobs(conn, rows, stats: dict[str, Any]) -> None:
    for row in rows:
        job_id = str(row["job_id"])
        legacy_kind = str(_value(row, "job_type", "scan") or "scan")
        raw_root_id = _text(_value(row, "root_id"))
        root_id = _existing_reference(conn, "library_roots", "root_id", raw_root_id)
        if raw_root_id and root_id is None:
            stats["orphan_roots"] += 1
        raw_progress = _json_object(_value(row, "progress_json"), raw_key="progress_json_raw")
        rollback = _rollback_context(raw_progress, entity="job", entity_id=job_id)
        progress = _legacy_job_progress(row, orphan_root_id=raw_root_id if root_id is None else None)
        folder_path = _text(progress.get("target_folder_path"))
        existing = conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        if existing is not None:
            if str(existing["job_kind"]) != legacy_kind:
                raise ValueError(
                    f"legacy/canonical job identity conflict for {job_id}: "
                    f"kind {legacy_kind!r} != {existing['job_kind']!r}"
                )
            if root_id and existing["root_id"] and str(existing["root_id"]) != root_id:
                raise ValueError(
                    f"legacy/canonical job identity conflict for {job_id}: "
                    f"root {root_id!r} != {existing['root_id']!r}"
                )
            if rollback is not None:
                _merge_rollback_job(
                    conn,
                    existing=existing,
                    row=row,
                    progress=raw_progress,
                    snapshot=rollback[1],
                    stats=stats,
                )
            else:
                updates: list[str] = []
                params: list[Any] = []
                for column, value in (
                    ("root_id", root_id),
                    ("folder_path", folder_path),
                    ("progress_json", _json(progress)),
                    ("error_message", _text(_value(row, "error_message"))),
                    ("started_at", _text(_value(row, "started_at"))),
                    ("paused_at", _text(_value(row, "paused_at"))),
                    ("finished_at", _text(_value(row, "finished_at"))),
                ):
                    if existing[column] is None and value is not None:
                        updates.append(f"{column}=?")
                        params.append(value)
                if updates:
                    params.append(job_id)
                    conn.execute(f"UPDATE jobs SET {', '.join(updates)} WHERE job_id=?", params)
            stats["merged_jobs"] += 1
            continue

        status = _canonical_job_status(row, raw_progress)
        total_items, processed_items, success_items, failed_items, skipped_items = _canonical_job_counts(
            legacy_kind,
            row,
            raw_progress,
            status=status,
        )
        created_at = _text(_value(row, "created_at")) or "1970-01-01 00:00:00"
        started_at = _text(_value(row, "started_at"))
        last_heartbeat_at = _text(_value(row, "last_heartbeat_at")) or started_at or created_at
        conn.execute(
            """
            INSERT INTO jobs(
              job_id, job_kind, status, phase, root_id, folder_path,
              total_items, processed_items, success_items, failed_items, skipped_items,
              progress_json, error_message, created_at, queued_at, started_at,
              paused_at, finished_at, last_heartbeat_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                legacy_kind,
                status,
                str(_value(row, "scan_phase", "processing") or "processing"),
                root_id,
                folder_path,
                total_items,
                processed_items,
                success_items,
                failed_items,
                skipped_items,
                _json(progress),
                _text(_value(row, "error_message")),
                created_at,
                created_at,
                started_at,
                _text(_value(row, "paused_at")),
                _text(_value(row, "finished_at")),
                last_heartbeat_at,
            ),
        )
        stats["inserted_jobs"] += 1


def _merge_rollback_job(
    conn,
    *,
    existing,
    row,
    progress: dict[str, Any],
    snapshot: dict[str, Any],
    stats: dict[str, Any],
) -> None:
    clean_progress = _without_rollback_context(progress)
    current = {
        "status": str(row["status"]),
        "scan_phase": str(_value(row, "scan_phase", "processing") or "processing"),
        "total_files": _integer(_value(row, "total_files")),
        "processed_files": _integer(_value(row, "processed_files")),
        "created_assets": _integer(_value(row, "created_assets")),
        "updated_assets": _integer(_value(row, "updated_assets")),
        "skipped_files": _integer(_value(row, "skipped_files")),
        "failed_files": _integer(_value(row, "failed_files")),
        "progress_json": _json(clean_progress),
        "paused_at": _text(_value(row, "paused_at")),
        "last_heartbeat_at": _text(_value(row, "last_heartbeat_at")),
        "error_message": _text(_value(row, "error_message")),
        "started_at": _text(_value(row, "started_at")),
        "finished_at": _text(_value(row, "finished_at")),
    }
    changed = {key for key, value in current.items() if snapshot.get(key) != value}
    updates: dict[str, Any] = {}
    if "status" in changed:
        updates["status"] = _JOB_STATUS_MAP.get(current["status"], current["status"])
    if "scan_phase" in changed:
        updates["phase"] = current["scan_phase"]
    for legacy_column, canonical_column in (
        ("error_message", "error_message"),
        ("started_at", "started_at"),
        ("paused_at", "paused_at"),
        ("finished_at", "finished_at"),
    ):
        if legacy_column in changed:
            updates[canonical_column] = current[legacy_column]
    if changed.intersection(
        {"status", "total_files", "processed_files", "failed_files", "skipped_files", "progress_json"}
    ):
        canonical_status = _JOB_STATUS_MAP.get(current["status"], current["status"])
        total, processed, success, failed, skipped = _canonical_job_counts(
            str(existing["job_kind"]),
            row,
            clean_progress,
            status=canonical_status,
        )
        updates.update(
            {
                "total_items": total,
                "processed_items": processed,
                "success_items": success,
                "failed_items": failed,
                "skipped_items": skipped,
            }
        )
    if "last_heartbeat_at" in changed and current["last_heartbeat_at"] is not None:
        updates["last_heartbeat_at"] = current["last_heartbeat_at"]
    if changed.intersection({"progress_json", "created_assets", "updated_assets"}):
        if changed.intersection({"created_assets", "updated_assets"}):
            legacy = clean_progress.get("_legacy")
            if not isinstance(legacy, dict):
                legacy = {}
                clean_progress["_legacy"] = legacy
            legacy.update(
                {
                    "table": "scan_jobs",
                    "created_assets": current["created_assets"],
                    "updated_assets": current["updated_assets"],
                }
            )
        updates["progress_json"] = _json(clean_progress)
    if updates:
        assignments = ", ".join(f"{column}=?" for column in updates)
        conn.execute(
            f"UPDATE jobs SET {assignments} WHERE job_id=?",
            (*updates.values(), existing["job_id"]),
        )
    stats["merged_rollback_jobs"] += 1


def _migrate_items(conn, rows, stats: dict[str, Any]) -> None:
    parent_statuses = {
        str(row["job_id"]): str(row["status"])
        for row in conn.execute("SELECT job_id, status FROM jobs").fetchall()
    }
    asset_ids = {str(row["asset_id"]) for row in conn.execute("SELECT asset_id FROM assets").fetchall()}
    canonical_item_ids: set[str] = set()
    canonical_items_by_identity: dict[tuple[str, str, str, str], tuple[str, str]] = {}
    for row in conn.execute(
        "SELECT item_id, job_id, stage, status, asset_id, relative_path FROM job_items"
    ).fetchall():
        item_id = str(row["item_id"])
        canonical_item_ids.add(item_id)
        identities = _item_identity_keys(
            job_id=str(row["job_id"]),
            stage=str(row["stage"]),
            asset_id=_text(row["asset_id"]),
            relative_path=_text(row["relative_path"]),
        )
        for identity in identities:
            canonical_items_by_identity[identity] = (item_id, str(row["status"]))
    normalized_legacy_identities: set[tuple[str, str, str, str]] = set()
    pending_values: list[tuple[Any, ...]] = []
    for row in rows:
        job_id = str(row["job_id"])
        parent_status = parent_statuses.get(job_id)
        if parent_status is None:
            raise ValueError(f"legacy scan item references missing job: {row['item_id']} -> {job_id}")
        raw_asset_id = _text(_value(row, "asset_id"))
        asset_id = raw_asset_id if raw_asset_id in asset_ids else None
        relative_path = _text(_value(row, "relative_path"))
        if raw_asset_id and asset_id is None:
            stats["orphan_assets"] += 1
        if asset_id is None and not relative_path:
            raise ValueError(f"legacy scan item loses its only identity after orphan repair: {row['item_id']}")
        normalized_identities = _item_identity_keys(
            job_id=job_id,
            stage=str(row["stage"]),
            asset_id=asset_id,
            relative_path=relative_path,
        )
        if not normalized_identities:
            raise ValueError(f"legacy scan item has no canonical identity: {row['item_id']}")
        colliding_identity = next(
            (identity for identity in normalized_identities if identity in normalized_legacy_identities),
            None,
        )
        if colliding_identity is not None:
            raise ValueError(f"legacy scan item identity collides after reference repair: {colliding_identity!r}")
        normalized_legacy_identities.update(normalized_identities)

        canonical_matches = {
            canonical_items_by_identity[identity]
            for identity in normalized_identities
            if identity in canonical_items_by_identity
        }
        if len({match[0] for match in canonical_matches}) > 1:
            raise ValueError(f"legacy scan item matches multiple canonical rows: {row['item_id']}")
        canonical_item = next(iter(canonical_matches), None)
        item_id = str(row["item_id"])
        if item_id in canonical_item_ids and canonical_item is not None and canonical_item[0] != item_id:
            raise ValueError(
                "legacy/canonical item cross-claim: "
                f"item_id {item_id!r} is already canonical while its logical identity belongs to {canonical_item[0]!r}"
            )
        if canonical_item is not None:
            raw_diagnostic = _json_object(_value(row, "diagnostic_json"), raw_key="legacy_json_raw")
            rollback = _rollback_context(raw_diagnostic, entity="item", entity_id=item_id)
            if rollback is not None:
                if canonical_item[0] != item_id:
                    raise ValueError(
                        "rollback scan item identity no longer matches its canonical row: "
                        f"{item_id!r} != {canonical_item[0]!r}"
                    )
                _merge_rollback_item(
                    conn,
                    item_id=item_id,
                    canonical_status=canonical_item[1],
                    parent_status=parent_status,
                    row=row,
                    diagnostic=raw_diagnostic,
                    snapshot=rollback[1],
                    stats=stats,
                )
            stats["deduplicated_items"] += 1
            continue

        if item_id in canonical_item_ids:
            raise ValueError(f"legacy/canonical item_id identity conflict for {item_id}")

        diagnostic = _legacy_json_payload(
            _value(row, "diagnostic_json"),
            provenance={"table": "scan_job_items", "legacy_item_id": item_id, "legacy_status": str(row["status"])},
        )
        status = _canonical_item_status(row, diagnostic)
        settled_status = _TERMINAL_ITEM_STATUS.get(parent_status)
        if settled_status and status in {"pending", "running"}:
            status = settled_status
            stats["settled_items"] += 1
        source = {"migration": {"table": "scan_job_items", "legacy_item_id": item_id}}
        if raw_asset_id and asset_id is None:
            source["migration"]["orphan_asset_id"] = raw_asset_id
        created_at = _text(_value(row, "created_at")) or "1970-01-01 00:00:00"
        finished_at = _text(_value(row, "finished_at"))
        if status not in {"pending", "running"} and finished_at is None:
            finished_at = _text(_value(row, "started_at")) or created_at
        pending_values.append(
            (
                item_id,
                job_id,
                str(row["stage"]),
                status,
                asset_id,
                relative_path,
                _json(source),
                _integer(_value(row, "total_units")),
                _integer(_value(row, "processed_units")),
                _text(_value(row, "error_message")),
                _json(diagnostic),
                created_at,
                _text(_value(row, "started_at")),
                finished_at,
            )
        )
        canonical_item_ids.add(item_id)
        for identity in normalized_identities:
            canonical_items_by_identity[identity] = (item_id, status)
        stats["inserted_items"] += 1
        if len(pending_values) >= 1000:
            _insert_item_batch(conn, pending_values)
            pending_values.clear()
    if pending_values:
        _insert_item_batch(conn, pending_values)


def _merge_rollback_item(
    conn,
    *,
    item_id: str,
    canonical_status: str,
    parent_status: str,
    row,
    diagnostic: dict[str, Any],
    snapshot: dict[str, Any],
    stats: dict[str, Any],
) -> None:
    clean_diagnostic = _without_rollback_context(diagnostic)
    current = {
        "status": str(row["status"]),
        "total_units": _integer(_value(row, "total_units")),
        "processed_units": _integer(_value(row, "processed_units")),
        "diagnostic_json": _json(clean_diagnostic),
        "error_message": _text(_value(row, "error_message")),
        "started_at": _text(_value(row, "started_at")),
        "finished_at": _text(_value(row, "finished_at")),
    }
    changed = {key for key, value in current.items() if snapshot.get(key) != value}
    desired_status = canonical_status
    if "status" in changed:
        desired_status = _ITEM_STATUS_MAP.get(current["status"], current["status"])
    settled_status = _TERMINAL_ITEM_STATUS.get(parent_status)
    if settled_status and desired_status in {"pending", "running"}:
        desired_status = settled_status
        stats["settled_items"] += 1

    updates: dict[str, Any] = {}
    if desired_status != canonical_status:
        updates["status"] = desired_status
    for legacy_column, canonical_column in (
        ("total_units", "total_units"),
        ("processed_units", "processed_units"),
        ("error_message", "error_message"),
        ("started_at", "started_at"),
        ("finished_at", "finished_at"),
    ):
        if legacy_column in changed:
            updates[canonical_column] = current[legacy_column]
    if "diagnostic_json" in changed:
        updates["diagnostic_json"] = _json(clean_diagnostic)
    if desired_status not in {"pending", "running"} and current["finished_at"] is None:
        updates.setdefault(
            "finished_at",
            current["started_at"] or _text(_value(row, "created_at")) or "1970-01-01 00:00:00",
        )
    if updates:
        assignments = ", ".join(f"{column}=?" for column in updates)
        conn.execute(
            f"UPDATE job_items SET {assignments} WHERE item_id=?",
            (*updates.values(), item_id),
        )
    stats["merged_rollback_items"] += 1


def _insert_item_batch(conn, values: list[tuple[Any, ...]]) -> None:
    conn.executemany(
        """
        INSERT INTO job_items(
          item_id, job_id, stage, status, asset_id, relative_path, source_json,
          total_units, processed_units, error_message, diagnostic_json,
          created_at, started_at, finished_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        values,
    )


def _migrate_events(conn, rows, stats: dict[str, Any]) -> None:
    job_ids = {str(row["job_id"]) for row in conn.execute("SELECT job_id FROM jobs").fetchall()}
    canonical_events_by_id: dict[str, dict[str, Any]] = {}
    available_by_semantic: dict[tuple[Any, ...], list[str]] = {}
    for row in conn.execute(
        """
        SELECT event_id, job_id, event_type, previous_status, next_status,
               actor, safe_boundary, payload_json
        FROM job_events
        """
    ).fetchall():
        event_id = str(row["event_id"])
        canonical_events_by_id[event_id] = dict(row)
        available_by_semantic.setdefault(_event_semantic(row), []).append(event_id)
    pending_values: list[tuple[Any, ...]] = []
    for row in rows:
        job_id = str(row["job_id"])
        if job_id not in job_ids:
            raise ValueError(f"legacy lifecycle event references missing job: {row['event_id']} -> {job_id}")
        event_id = str(row["event_id"])
        raw_diagnostic = _json_object(_value(row, "diagnostic_json"), raw_key="legacy_json_raw")
        rollback = _rollback_context(raw_diagnostic, entity="event", entity_id=event_id)
        projection = _legacy_event_projection(
            row,
            diagnostic=raw_diagnostic,
            rollback=rollback[0] if rollback is not None else None,
            snapshot=rollback[1] if rollback is not None else None,
        )
        semantic = projection["semantic"]
        existing = canonical_events_by_id.get(event_id)
        if existing is not None:
            existing_semantic = _event_semantic(existing)
            if rollback is None:
                if existing_semantic != semantic:
                    raise ValueError(
                        "legacy/canonical event cross-claim: "
                        f"event_id {event_id!r} has semantic {existing_semantic!r}, not {semantic!r}"
                    )
            else:
                original_semantic = projection["original_semantic"]
                if original_semantic is None or existing_semantic != original_semantic:
                    raise ValueError(
                        "rollback lifecycle event no longer matches its canonical row: "
                        f"event_id {event_id!r} has semantic {existing_semantic!r}, expected {original_semantic!r}"
                    )
                _merge_rollback_event(conn, existing=existing, projection=projection)
                stats["merged_rollback_events"] += 1
            _consume_available_event(available_by_semantic, existing_semantic, event_id)
            stats["deduplicated_events"] += 1
            continue

        available = available_by_semantic.get(semantic)
        if available:
            available.pop()
            stats["deduplicated_events"] += 1
            continue
        pending_values.append(
            (
                event_id,
                job_id,
                projection["event_type"],
                projection["previous_status"],
                projection["next_status"],
                projection["actor"],
                projection["safe_boundary"],
                projection["payload_json"],
                _text(_value(row, "created_at")) or "1970-01-01 00:00:00",
            )
        )
        canonical_events_by_id[event_id] = {
            "event_id": event_id,
            "job_id": job_id,
            "event_type": projection["event_type"],
            "previous_status": projection["previous_status"],
            "next_status": projection["next_status"],
            "actor": projection["actor"],
            "safe_boundary": projection["safe_boundary"],
            "payload_json": projection["payload_json"],
        }
        stats["inserted_events"] += 1
        if len(pending_values) >= 1000:
            _insert_event_batch(conn, pending_values)
            pending_values.clear()
    if pending_values:
        _insert_event_batch(conn, pending_values)


def _insert_event_batch(conn, values: list[tuple[Any, ...]]) -> None:
    conn.executemany(
        """
        INSERT INTO job_events(
          event_id, job_id, event_type, previous_status, next_status,
          actor, safe_boundary, payload_json, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        values,
    )


def _legacy_event_projection(
    row,
    *,
    diagnostic: dict[str, Any],
    rollback: dict[str, Any] | None,
    snapshot: dict[str, Any] | None,
) -> dict[str, Any]:
    job_id = str(row["job_id"])
    event_type = str(row["action"])
    previous_status = _canonical_event_status(_text(_value(row, "previous_status")))
    next_status = _canonical_event_status(_text(_value(row, "next_status")))
    safe_boundary = _text(_value(row, "safe_boundary"))
    clean_diagnostic = _without_rollback_context(diagnostic)
    actor = "legacy-migration"
    payload_json = _json(
        _legacy_json_payload(
            _value(row, "diagnostic_json"),
            provenance={"table": "job_lifecycle_events", "legacy_event_id": str(row["event_id"])},
        )
    )
    original_semantic: tuple[Any, ...] | None = None
    if rollback is not None and snapshot is not None:
        current = {
            "action": str(row["action"]),
            "previous_status": _text(_value(row, "previous_status")),
            "next_status": _text(_value(row, "next_status")),
            "safe_boundary": safe_boundary,
            "diagnostic_json": _json(clean_diagnostic),
        }
        changed = {key for key, value in current.items() if snapshot.get(key) != value}
        original_event_type = str(rollback.get("event_type") or "")
        original_previous = _canonical_rollback_event_status(rollback.get("previous_status"))
        original_next = _canonical_rollback_event_status(rollback.get("next_status"))
        original_safe_boundary = _text(rollback.get("safe_boundary"))
        original_semantic = (
            job_id,
            original_event_type,
            original_previous,
            original_next,
            original_safe_boundary,
        )
        if "action" not in changed:
            event_type = original_event_type
        if "previous_status" not in changed:
            previous_status = original_previous
        if "next_status" not in changed:
            next_status = original_next
        if "safe_boundary" not in changed:
            safe_boundary = original_safe_boundary
        actor = str(rollback.get("actor") or "legacy-migration")
        if "diagnostic_json" not in changed:
            payload_json = rollback.get("payload_json")
        else:
            payload_json = _json(clean_diagnostic)
    return {
        "semantic": (job_id, event_type, previous_status, next_status, safe_boundary),
        "original_semantic": original_semantic,
        "event_type": event_type,
        "previous_status": previous_status,
        "next_status": next_status,
        "actor": actor,
        "safe_boundary": safe_boundary,
        "payload_json": payload_json,
    }


def _merge_rollback_event(conn, *, existing: dict[str, Any], projection: dict[str, Any]) -> None:
    desired = {
        "event_type": projection["event_type"],
        "previous_status": projection["previous_status"],
        "next_status": projection["next_status"],
        "actor": projection["actor"],
        "safe_boundary": projection["safe_boundary"],
        "payload_json": projection["payload_json"],
    }
    updates = {column: value for column, value in desired.items() if existing[column] != value}
    if not updates:
        return
    assignments = ", ".join(f"{column}=?" for column in updates)
    conn.execute(
        f"UPDATE job_events SET {assignments} WHERE event_id=?",
        (*updates.values(), existing["event_id"]),
    )


def _consume_available_event(
    available_by_semantic: dict[tuple[Any, ...], list[str]],
    semantic: tuple[Any, ...],
    event_id: str,
) -> None:
    available = available_by_semantic.get(semantic)
    if not available:
        return
    try:
        available.remove(event_id)
    except ValueError:
        return


def _validate_parity(conn) -> dict[str, int]:
    jobs = conn.execute("SELECT * FROM scan_jobs").fetchall()
    has_items = table_exists(conn, "scan_job_items")
    has_events = table_exists(conn, "job_lifecycle_events")
    canonical_jobs = {
        str(row["job_id"]): row
        for row in conn.execute("SELECT job_id, job_kind, root_id FROM jobs").fetchall()
    }
    root_ids = {str(row["root_id"]) for row in conn.execute("SELECT root_id FROM library_roots").fetchall()}
    for row in jobs:
        canonical = canonical_jobs.get(str(row["job_id"]))
        if canonical is None or str(canonical["job_kind"]) != str(_value(row, "job_type", "scan") or "scan"):
            raise RuntimeError(f"legacy job parity failed for {row['job_id']}")
        raw_root_id = _text(_value(row, "root_id"))
        if raw_root_id in root_ids and canonical["root_id"] != raw_root_id:
            raise RuntimeError(f"legacy job root parity failed for {row['job_id']}")
    if has_items:
        asset_ids = {str(row["asset_id"]) for row in conn.execute("SELECT asset_id FROM assets").fetchall()}
        canonical_identities = {
            identity
            for row in conn.execute("SELECT job_id, stage, asset_id, relative_path FROM job_items").fetchall()
            for identity in _item_identity_keys(
                job_id=str(row["job_id"]),
                stage=str(row["stage"]),
                asset_id=_text(row["asset_id"]),
                relative_path=_text(row["relative_path"]),
            )
        }
        item_cursor = conn.execute("SELECT * FROM scan_job_items")
        try:
            for row in item_cursor:
                raw_asset_id = _text(_value(row, "asset_id"))
                identities = _item_identity_keys(
                    job_id=str(row["job_id"]),
                    stage=str(row["stage"]),
                    asset_id=raw_asset_id if raw_asset_id in asset_ids else None,
                    relative_path=_text(_value(row, "relative_path")),
                )
                if not any(identity in canonical_identities for identity in identities):
                    raise RuntimeError(f"legacy item parity failed for {row['item_id']}")
        finally:
            item_cursor.close()
    if has_events:
        canonical_event_counts: dict[tuple[Any, ...], int] = {}
        for row in conn.execute(
            "SELECT job_id, event_type, previous_status, next_status, safe_boundary FROM job_events"
        ).fetchall():
            semantic = _event_semantic(row)
            canonical_event_counts[semantic] = canonical_event_counts.get(semantic, 0) + 1
        event_cursor = conn.execute("SELECT * FROM job_lifecycle_events")
        try:
            for row in event_cursor:
                event_id = str(row["event_id"])
                diagnostic = _json_object(_value(row, "diagnostic_json"), raw_key="legacy_json_raw")
                rollback = _rollback_context(diagnostic, entity="event", entity_id=event_id)
                semantic = _legacy_event_projection(
                    row,
                    diagnostic=diagnostic,
                    rollback=rollback[0] if rollback is not None else None,
                    snapshot=rollback[1] if rollback is not None else None,
                )
                semantic = semantic["semantic"]
                remaining = canonical_event_counts.get(semantic, 0)
                if remaining <= 0:
                    raise RuntimeError(f"legacy event parity failed for {row['event_id']}")
                canonical_event_counts[semantic] = remaining - 1
        finally:
            event_cursor.close()
    foreign_keys = conn.execute("PRAGMA foreign_key_check").fetchall()
    if foreign_keys:
        raise RuntimeError(f"foreign-key parity failed before legacy job retirement: {len(foreign_keys)} issue(s)")
    return {
        "verified_jobs": len(jobs),
        "verified_items": _table_count(conn, "scan_job_items") if has_items else 0,
        "verified_events": _table_count(conn, "job_lifecycle_events") if has_events else 0,
    }


def _ensure_lookup_indexes(conn) -> None:
    conn.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uidx_job_items_identity_asset
        ON job_items(job_id, stage, asset_id)
        WHERE asset_id IS NOT NULL
        """
    )
    # Stage 2 indexed paths only after asset detachment. Rebuild the index so
    # a logical path cannot be duplicated before an asset is later deleted.
    conn.execute("DROP INDEX IF EXISTS uidx_job_items_identity_path")
    conn.execute(
        """
        CREATE UNIQUE INDEX uidx_job_items_identity_path
        ON job_items(job_id, stage, relative_path)
        WHERE relative_path IS NOT NULL
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_job_events_semantic
        ON job_events(job_id, event_type, previous_status, next_status, safe_boundary)
        """
    )


def _validate_canonical_item_identities(conn) -> None:
    missing = conn.execute(
        """
        SELECT item_id, job_id, stage
        FROM job_items
        WHERE asset_id IS NULL AND COALESCE(relative_path, '')=''
        LIMIT 1
        """
    ).fetchone()
    if missing:
        raise ValueError(f"canonical job item has no logical identity: {dict(missing)!r}")
    duplicate_asset = conn.execute(
        """
        SELECT job_id, stage, asset_id, COUNT(*) AS count
        FROM job_items
        WHERE asset_id IS NOT NULL
        GROUP BY job_id, stage, asset_id
        HAVING COUNT(*) > 1
        LIMIT 1
        """
    ).fetchone()
    if duplicate_asset:
        raise ValueError(f"duplicate canonical job item asset identity: {dict(duplicate_asset)!r}")
    duplicate_path = conn.execute(
        """
        SELECT job_id, stage, relative_path, COUNT(*) AS count
        FROM job_items
        WHERE relative_path IS NOT NULL
        GROUP BY job_id, stage, relative_path
        HAVING COUNT(*) > 1
        LIMIT 1
        """
    ).fetchone()
    if duplicate_path:
        raise ValueError(f"duplicate canonical job item path identity: {dict(duplicate_path)!r}")


def _table_count(conn, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) AS count FROM {table}").fetchone()["count"] or 0)


def _item_identity_keys(
    *,
    job_id: str,
    stage: str,
    asset_id: str | None,
    relative_path: str | None,
) -> tuple[tuple[str, str, str, str], ...]:
    identities: list[tuple[str, str, str, str]] = []
    if asset_id:
        identities.append((job_id, stage, "asset", asset_id))
    if relative_path:
        identities.append((job_id, stage, "path", relative_path))
    return tuple(identities)


def _event_semantic(row) -> tuple[Any, ...]:
    return (
        str(row["job_id"]),
        str(row["event_type"]),
        _text(row["previous_status"]),
        _text(row["next_status"]),
        _text(row["safe_boundary"]),
    )


def _rollback_context(
    payload: dict[str, Any],
    *,
    entity: str,
    entity_id: str,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    rollback = payload.get("_canonical_rollback")
    if not isinstance(rollback, dict):
        return None
    provenance = rollback.get("_provenance")
    snapshot = rollback.get("_legacy_snapshot")
    if not isinstance(provenance, dict) or not isinstance(snapshot, dict):
        return None
    if (
        provenance.get("source") != ROLLBACK_PROVENANCE_SOURCE
        or provenance.get("version") != ROLLBACK_PROVENANCE_VERSION
        or provenance.get("entity") != entity
        or str(provenance.get("entity_id")) != entity_id
    ):
        return None
    return rollback, snapshot


def _without_rollback_context(payload: dict[str, Any]) -> dict[str, Any]:
    clean = dict(payload)
    clean.pop("_canonical_rollback", None)
    return clean


def _canonical_job_status(row, progress: dict[str, Any]) -> str:
    status = str(row["status"])
    context = _rollback_context(progress, entity="job", entity_id=str(row["job_id"]))
    if context is not None and context[1].get("status") == status:
        rollback = context[0]
        original = _text(rollback.get("job_status"))
        if original in CANONICAL_JOB_STATUSES:
            return original
    return _JOB_STATUS_MAP.get(status, status)


def _canonical_item_status(row, diagnostic: dict[str, Any]) -> str:
    status = str(row["status"])
    context = _rollback_context(diagnostic, entity="item", entity_id=str(row["item_id"]))
    if context is not None and context[1].get("status") == status:
        rollback = context[0]
        original = _text(rollback.get("item_status"))
        if original in CANONICAL_ITEM_STATUSES:
            return original
    return _ITEM_STATUS_MAP.get(status, status)


def _canonical_event_status(status: str | None) -> str | None:
    if status is None:
        return None
    return _JOB_STATUS_MAP.get(status, status)


def _canonical_rollback_event_status(value: Any) -> str | None:
    status = _text(value)
    if status is None:
        return None
    if status not in CANONICAL_JOB_STATUSES:
        raise ValueError(f"invalid canonical event status in rollback provenance: {status!r}")
    return status


def _canonical_job_counts(
    job_kind: str,
    row,
    progress: dict[str, Any],
    *,
    status: str,
) -> tuple[int, int, int, int, int]:
    total = _integer(_value(row, "total_files"))
    legacy_processed = _integer(_value(row, "processed_files"))
    failed = _integer(_value(row, "failed_files"))
    skipped = _integer(_value(row, "skipped_files"))
    if job_kind == "scan":
        _validate_legacy_count_bounds(
            row,
            total=total,
            processed=legacy_processed,
            outcomes=legacy_processed + skipped,
            minimum_processed=failed,
        )
        success = max(0, legacy_processed - failed)
        processed = success + failed + skipped
    elif job_kind == "image_cluster":
        singleton = _integer(progress.get("singleton_images"))
        missing = _integer(progress.get("missing_vectors"))
        skipped = max(skipped, singleton + missing)
        success = _integer(progress.get("clustered_images"))
        if success == 0 and legacy_processed:
            success = max(0, legacy_processed - singleton - failed)
        _validate_legacy_count_bounds(
            row,
            total=total,
            processed=legacy_processed,
            outcomes=success + failed + skipped,
        )
        processed = success + failed + skipped if status in _TERMINAL_ITEM_STATUS else legacy_processed
    else:
        _validate_legacy_count_bounds(
            row,
            total=total,
            processed=legacy_processed,
            outcomes=legacy_processed,
            minimum_processed=failed + skipped,
        )
        processed = legacy_processed
        success = max(0, processed - failed - skipped)
    if total > 0:
        processed = min(total, processed)
    success = min(success, max(0, processed - failed - skipped))
    return total, processed, success, failed, skipped


def _validate_legacy_count_bounds(
    row,
    *,
    total: int,
    processed: int,
    outcomes: int,
    minimum_processed: int = 0,
) -> None:
    invalid = processed < minimum_processed
    if total == 0:
        invalid = invalid or processed > 0 or outcomes > 0
    else:
        invalid = invalid or processed > total or outcomes > total
    if invalid:
        raise ValueError(
            "contradictory legacy job counts for "
            f"{row['job_id']}: total={total}, processed={processed}, outcomes={outcomes}, "
            f"minimum_processed={minimum_processed}"
        )


def _legacy_job_progress(row, *, orphan_root_id: str | None) -> dict[str, Any]:
    progress = _json_object(_value(row, "progress_json"), raw_key="progress_json_raw")
    legacy = progress.get("_legacy")
    if not isinstance(legacy, dict):
        legacy = {}
        progress["_legacy"] = legacy
    legacy.update(
        {
            "table": "scan_jobs",
            "created_assets": _integer(_value(row, "created_assets")),
            "updated_assets": _integer(_value(row, "updated_assets")),
        }
    )
    if orphan_root_id:
        legacy["orphan_root_id"] = orphan_root_id
    return progress


def _legacy_json_payload(value: Any, *, provenance: dict[str, Any]) -> dict[str, Any]:
    payload = _json_object(value, raw_key="legacy_json_raw")
    legacy = payload.get("_legacy")
    if not isinstance(legacy, dict):
        legacy = {}
        payload["_legacy"] = legacy
    legacy.update(provenance)
    return payload


def _json_object(value: Any, *, raw_key: str) -> dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    if value in (None, ""):
        return {}
    try:
        decoded = json.loads(str(value))
    except (TypeError, ValueError):
        return {"_legacy": {raw_key: str(value)}}
    if isinstance(decoded, dict):
        return decoded
    return {"_legacy": {raw_key: decoded}}


def _existing_reference(conn, table: str, column: str, value: str | None) -> str | None:
    if not value:
        return None
    row = conn.execute(f"SELECT 1 FROM {table} WHERE {column}=?", (value,)).fetchone()
    return value if row is not None else None


def _value(row, key: str, default: Any = None) -> Any:
    try:
        return row[key]
    except (KeyError, IndexError):
        return default


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if text else None


def _integer(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


__all__ = [
    "CANONICAL_ITEM_STATUSES",
    "CANONICAL_JOB_STATUSES",
    "LEGACY_ITEM_STATUSES",
    "LEGACY_JOB_STATUSES",
    "backfill_legacy_scan_jobs",
    "retire_legacy_scan_job_tables",
]
