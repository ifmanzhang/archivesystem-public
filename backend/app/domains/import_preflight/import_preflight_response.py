from __future__ import annotations

import json
import sqlite3

from backend.app.dtos.import_preflight import ImportPreflightGroupDto, ImportPreflightPlanDto


CATEGORY_LABELS = {
    "new": "新增",
    "changed": "需更新",
    "existing": "已在库",
    "duplicate": "重复",
    "skipped": "跳过",
}
PLAN_GROUP_SAMPLE_LIMIT = 80


def plan_response(conn: sqlite3.Connection, plan_id: str) -> ImportPreflightPlanDto:
    plan = conn.execute("SELECT * FROM import_preflight_plans WHERE plan_id=?", (plan_id,)).fetchone()
    if not plan:
        raise ValueError("import preflight plan not found")
    totals = json.loads(plan["totals_json"])
    groups = _plan_groups(conn, plan_id)
    importable = int(totals.get("new_items", 0) or 0) + int(totals.get("changed_items", 0) or 0)
    return {
        "plan_id": plan["plan_id"],
        "plan_hash": plan["plan_hash"],
        "status": plan["status"],
        "root_path": plan["root_path"],
        "target_root_id": plan["target_root_id"],
        "target_root_path": plan["target_root_path"],
        "media_types": json.loads(plan["media_types_json"]),
        "include_jpegs": bool(plan["include_jpegs"]),
        "dedupe_strategy": plan["dedupe_strategy"],
        "expires_at": plan["expires_at"],
        "created_at": plan["created_at"],
        "totals": totals,
        "groups": groups,
        "can_execute": plan["status"] == "pending" and importable > 0,
        "error_message": plan["error_message"],
    }


def plan_group_response(
    conn: sqlite3.Connection,
    plan_id: str,
    category: str,
    *,
    offset: int,
    limit: int,
) -> ImportPreflightGroupDto:
    row = conn.execute(
        """
        SELECT COUNT(*) AS items, COALESCE(SUM(size_bytes), 0) AS bytes
        FROM import_preflight_items
        WHERE plan_id=? AND category=?
        """,
        (plan_id, category),
    ).fetchone()
    samples = [
        dict(sample)
        for sample in conn.execute(
            """
            SELECT item_id, category, source_relative_path, target_relative_path,
                   absolute_path, file_name, size_bytes, media_type, file_format,
                   reason, match_asset_id, match_root_id, match_root_name, match_relative_path
            FROM import_preflight_items
            WHERE plan_id=? AND category=?
            ORDER BY source_relative_path
            LIMIT ? OFFSET ?
            """,
            (plan_id, category, limit, offset),
        ).fetchall()
    ]
    return {
        "category": category,
        "label": CATEGORY_LABELS[category],
        "items": int(row["items"] or 0),
        "bytes": int(row["bytes"] or 0),
        "will_import": category == "new",
        "requires_decision": category == "changed",
        "samples": samples,
    }


def _plan_groups(conn: sqlite3.Connection, plan_id: str) -> list[ImportPreflightGroupDto]:
    return [
        plan_group_response(conn, plan_id, category, offset=0, limit=PLAN_GROUP_SAMPLE_LIMIT)
        for category in CATEGORY_LABELS
    ]
