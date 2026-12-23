from __future__ import annotations

import json
import sqlite3
import threading
from typing import Any, Callable

from backend.app.core.errors import NotFoundError
from backend.app.core.ids import new_id
from backend.app.core.config import Settings
from backend.app.domains.assets.adjustment_model import default_baseline, normalize_adjustments
from backend.app.domains.assets.adjustments import (
    ADJUSTMENT_VERSION,
    adjustment_copy_skip_reason,
    asset_adjustment_baseline,
    asset_adjustment_target_row,
    copy_asset_adjustments,
    delete_adjusted_preview_artifact,
    write_asset_adjustments,
)
from backend.app.infrastructure.sqlite.database import rows_to_dicts


PRESET_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS adjustment_presets (
  preset_id TEXT PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  adjustment_json TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 2,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""


class AdjustmentPresetService:
    def __init__(self, *, settings: Settings, lock: threading.RLock, require_conn: Callable[[], Any]) -> None:
        self.settings = settings
        self._lock = lock
        self.require_conn = require_conn

    def list_presets(self) -> list[dict[str, Any]]:
        return list_adjustment_presets(self.require_conn())

    def get_preset(self, preset_id: str) -> dict[str, Any]:
        return get_adjustment_preset(self.require_conn(), preset_id)

    def create_preset(self, name: str, adjustments: dict[str, Any] | None) -> dict[str, Any]:
        with self._lock:
            conn = self.require_conn()
            preset = create_adjustment_preset(conn, name, adjustments)
            conn.commit()
            return preset

    def update_preset(self, preset_id: str, *, name: str | None = None, adjustments: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            conn = self.require_conn()
            preset = update_adjustment_preset(conn, preset_id, name=name, adjustments=adjustments)
            conn.commit()
            return preset

    def delete_preset(self, preset_id: str) -> dict[str, Any]:
        with self._lock:
            conn = self.require_conn()
            deleted = delete_adjustment_preset(conn, preset_id)
            conn.commit()
            return deleted

    def copy_adjustments(self, source_asset_id: str, target_asset_ids: list[str]) -> dict[str, Any]:
        with self._lock:
            return copy_asset_adjustments(self.settings, self.require_conn(), source_asset_id, target_asset_ids)

    def apply_preset_to_assets(self, preset_id: str, target_asset_ids: list[str]) -> dict[str, Any]:
        with self._lock:
            return apply_adjustment_preset_to_assets(self.settings, self.require_conn(), preset_id, target_asset_ids)


def ensure_adjustment_presets_table(conn) -> None:
    conn.execute(PRESET_TABLE_SQL)


def list_adjustment_presets(conn) -> list[dict[str, Any]]:
    ensure_adjustment_presets_table(conn)
    rows = rows_to_dicts(
        conn.execute(
            """
            SELECT preset_id, name, adjustment_json, version, created_at, updated_at
            FROM adjustment_presets
            ORDER BY lower(name), created_at DESC
            """
        ).fetchall()
    )
    return [preset_from_row(row) for row in rows]


def get_adjustment_preset(conn, preset_id: str) -> dict[str, Any]:
    ensure_adjustment_presets_table(conn)
    row = conn.execute(
        """
        SELECT preset_id, name, adjustment_json, version, created_at, updated_at
        FROM adjustment_presets
        WHERE preset_id=?
        """,
        (preset_id,),
    ).fetchone()
    if not row:
        raise NotFoundError("adjustment preset not found")
    return preset_from_row(dict(row))


def create_adjustment_preset(conn, name: str, adjustments: dict[str, Any] | None) -> dict[str, Any]:
    ensure_adjustment_presets_table(conn)
    preset_id = new_id()
    clean_name = clean_preset_name(name)
    normalized = normalize_preset_adjustments(adjustments)
    try:
        conn.execute(
            """
            INSERT INTO adjustment_presets(preset_id, name, adjustment_json, version)
            VALUES (?, ?, ?, ?)
            """,
            (preset_id, clean_name, adjustments_json(normalized), ADJUSTMENT_VERSION),
        )
    except sqlite3.IntegrityError as exc:
        raise ValueError("adjustment preset name already exists") from exc
    return get_adjustment_preset(conn, preset_id)


def update_adjustment_preset(conn, preset_id: str, *, name: str | None = None, adjustments: dict[str, Any] | None = None) -> dict[str, Any]:
    current = get_adjustment_preset(conn, preset_id)
    clean_name = clean_preset_name(name if name is not None else current["name"])
    normalized = normalize_preset_adjustments(adjustments if adjustments is not None else current["adjustments"])
    try:
        conn.execute(
            """
            UPDATE adjustment_presets
            SET name=?, adjustment_json=?, version=?, updated_at=CURRENT_TIMESTAMP
            WHERE preset_id=?
            """,
            (clean_name, adjustments_json(normalized), ADJUSTMENT_VERSION, preset_id),
        )
    except sqlite3.IntegrityError as exc:
        raise ValueError("adjustment preset name already exists") from exc
    return get_adjustment_preset(conn, preset_id)


def delete_adjustment_preset(conn, preset_id: str) -> dict[str, Any]:
    current = get_adjustment_preset(conn, preset_id)
    conn.execute("DELETE FROM adjustment_presets WHERE preset_id=?", (preset_id,))
    return {"preset_id": preset_id, "deleted": True, "name": current["name"]}


def apply_adjustment_preset_to_assets(settings: Settings, conn, preset_id: str, target_asset_ids: list[str]) -> dict[str, Any]:
    preset = get_adjustment_preset(conn, preset_id)
    results = []
    applied = 0
    skipped = 0
    seen_targets: set[str] = set()

    for target_asset_id in target_asset_ids:
        if target_asset_id in seen_targets:
            skipped += 1
            results.append({"asset_id": target_asset_id, "status": "skipped", "reason": "duplicate_target"})
            continue
        seen_targets.add(target_asset_id)
        target_row = asset_adjustment_target_row(conn, target_asset_id)
        reason = adjustment_copy_skip_reason(target_row)
        if reason is not None:
            skipped += 1
            results.append({"asset_id": target_asset_id, "status": "skipped", "reason": reason})
            continue
        target_baseline = asset_adjustment_baseline(settings, conn, target_asset_id)
        normalized = normalize_adjustments(preset["adjustments"], target_baseline)
        write_asset_adjustments(conn, target_asset_id, normalized)
        delete_adjusted_preview_artifact(settings, conn, target_asset_id)
        applied += 1
        results.append({"asset_id": target_asset_id, "status": "applied"})

    conn.commit()
    return {
        "preset_id": preset_id,
        "preset_name": preset["name"],
        "applied": applied,
        "skipped": skipped,
        "results": results,
    }


def clean_preset_name(name: str) -> str:
    clean = (name or "").strip()
    if not clean:
        raise ValueError("adjustment preset name is required")
    if len(clean) > 120:
        raise ValueError("adjustment preset name is too long")
    return clean


def normalize_preset_adjustments(adjustments: dict[str, Any] | None) -> dict[str, Any]:
    return normalize_adjustments(adjustments, default_baseline())


def adjustments_json(adjustments: dict[str, Any]) -> str:
    return json.dumps(adjustments, ensure_ascii=False, separators=(",", ":"))


def preset_from_row(row: dict[str, Any]) -> dict[str, Any]:
    try:
        adjustments = normalize_preset_adjustments(json.loads(row["adjustment_json"]))
    except Exception:
        adjustments = normalize_preset_adjustments(None)
    return {
        "preset_id": row["preset_id"],
        "name": row["name"],
        "adjustments": adjustments,
        "version": int(row["version"] or ADJUSTMENT_VERSION),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


__all__ = [
    "AdjustmentPresetService",
    "apply_adjustment_preset_to_assets",
    "create_adjustment_preset",
    "delete_adjustment_preset",
    "ensure_adjustment_presets_table",
    "get_adjustment_preset",
    "list_adjustment_presets",
    "update_adjustment_preset",
]
