from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from backend.app.core.errors import NotFoundError
from backend.app.domains.video.luts.video_luts import list_video_luts


def set_video_lut(
    conn,
    *,
    asset_id: str,
    lut_file: str | None,
    lut_dir: Path,
    get_asset: Callable[[str], dict[str, Any]],
) -> dict[str, Any]:
    asset = conn.execute("SELECT asset_id, media_type FROM assets WHERE asset_id=?", (asset_id,)).fetchone()
    if not asset or asset["media_type"] != "video":
        raise NotFoundError("video asset not found")
    normalized = (lut_file or "").replace("\\", "/").strip().lstrip("/")
    if not normalized:
        conn.execute("DELETE FROM asset_metadata WHERE asset_id=? AND key IN ('manual_lut_file', 'manual_lut_rule')", (asset_id,))
        conn.execute(
            """
            INSERT INTO asset_metadata(asset_id, key, value)
            VALUES (?, 'lut_status', 'unmatched')
            ON CONFLICT(asset_id, key) DO UPDATE SET value=excluded.value
            """,
            (asset_id,),
        )
        conn.commit()
        return get_asset(asset_id)

    available = {item["file"]: item for item in list_video_luts(lut_dir)}
    if normalized not in available:
        raise NotFoundError("video LUT not found")
    name = available[normalized].get("name") or normalized
    for key, value in {
        "manual_lut_file": normalized,
        "manual_lut_rule": name,
        "lut_status": "manual",
        "lut_rule": name,
    }.items():
        conn.execute(
            """
            INSERT INTO asset_metadata(asset_id, key, value)
            VALUES (?, ?, ?)
            ON CONFLICT(asset_id, key) DO UPDATE SET value=excluded.value
            """,
            (asset_id, key, value),
        )
    conn.commit()
    return get_asset(asset_id)
