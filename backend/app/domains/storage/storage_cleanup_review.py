from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.app.core.path_utils import canonical_artifact_type, normalize_folder_path
from backend.app.domains.video.video_models import VIDEO_KEYFRAME_TYPE, VIDEO_PROXY_TYPE
from backend.app.infrastructure.sqlite.database import rows_to_dicts


TYPE_LABELS = {
    "thumbnails": "缩略图",
    "full_previews": "全分辨率预览",
    "adjusted_previews": "调整预览",
    "video_proxies": "视频代理",
    "video_keyframes": "视频关键帧",
    "embeddings": "向量/Qdrant points",
    "scan_jobs": "历史扫描任务",
}


def cleanup_plan_review(conn, plan_id: str) -> dict[str, Any]:
    plan = conn.execute("SELECT * FROM cleanup_plans WHERE plan_id=?", (plan_id,)).fetchone()
    if not plan:
        return {}
    payload = json.loads(plan["payload_json"])
    asset_ids = sorted(set(payload.get("asset_ids", [])))
    asset_map = _asset_map(conn, asset_ids)
    root_map = _root_map(conn, asset_map, payload.get("scan_jobs", []))
    type_totals: dict[str, dict[str, Any]] = {}
    groups: dict[tuple[str, str | None, str], dict[str, Any]] = {}
    sample_paths: list[str] = []

    def add_item(
        item_type: str,
        *,
        asset_id: str | None,
        root_id: str | None,
        folder_path: str,
        bytes_total: int,
        sample_artifact_path: str | None = None,
    ) -> None:
        type_total = type_totals.setdefault(
            item_type,
            {"type": item_type, "label": TYPE_LABELS.get(item_type, item_type), "items": 0, "bytes": 0},
        )
        type_total["items"] += 1
        type_total["bytes"] += bytes_total
        asset = asset_map.get(asset_id or "")
        root = root_map.get(root_id or (asset or {}).get("root_id"))
        asset_path = str((asset or {}).get("relative_path") or "")
        normalized_folder = normalize_folder_path(folder_path or _asset_folder(asset))
        scope_path = asset_path or normalized_folder
        key = (item_type, (root or {}).get("root_id"), scope_path)
        group = groups.setdefault(
            key,
            {
                "type": item_type,
                "type_label": TYPE_LABELS.get(item_type, item_type),
                "root_id": (root or {}).get("root_id"),
                "root_name": (root or {}).get("display_name"),
                "root_status": (root or {}).get("status"),
                "root_path": (root or {}).get("root_path"),
                "asset_path": asset_path or None,
                "folder_path": normalized_folder,
                "folder_exists": _folder_exists(root, normalized_folder),
                "items": 0,
                "bytes": 0,
                "sample_asset_paths": [],
                "sample_artifact_paths": [],
            },
        )
        group["items"] += 1
        group["bytes"] += bytes_total
        if asset and len(group["sample_asset_paths"]) < 5:
            group["sample_asset_paths"].append(asset["relative_path"])
            if len(sample_paths) < 12:
                sample_paths.append(asset["relative_path"])
        if sample_artifact_path and len(group["sample_artifact_paths"]) < 5:
            group["sample_artifact_paths"].append(sample_artifact_path)

    for artifact in payload.get("artifacts", []):
        asset = asset_map.get(artifact.get("asset_id", ""))
        item_type = _artifact_cleanup_type(str(artifact.get("artifact_type") or ""))
        add_item(
            item_type,
            asset_id=artifact.get("asset_id"),
            root_id=(asset or {}).get("root_id"),
            folder_path=_asset_folder(asset),
            bytes_total=int(artifact.get("size_bytes") or 0),
            sample_artifact_path=str(artifact.get("artifact_path") or ""),
        )

    for embedding in payload.get("embeddings", []):
        asset = asset_map.get(embedding.get("asset_id", ""))
        add_item(
            "embeddings",
            asset_id=embedding.get("asset_id"),
            root_id=(asset or {}).get("root_id"),
            folder_path=_asset_folder(asset),
            bytes_total=0,
        )

    for job in payload.get("scan_jobs", []):
        add_item(
            "scan_jobs",
            asset_id=None,
            root_id=job.get("root_id"),
            folder_path="",
            bytes_total=0,
        )

    root_statuses = sorted({str(group.get("root_status") or "unknown") for group in groups.values()})
    safety_notes = [
        "不会删除原始素材文件。",
        "只会删除 ArchiveSystem 生成的派生文件、SQLite 派生记录、Qdrant points 或历史任务。",
    ]
    if "removed" in root_statuses:
        safety_notes.append("包含已从库中移除的素材目录残留；这些项目通常更适合清理。")
    if any(group.get("folder_exists") is False for group in groups.values()):
        safety_notes.append("部分源文件夹当前不可访问或已不存在；清理仍只影响派生数据。")
    return {
        "matched_types": sorted(type_totals.values(), key=lambda item: item["type"]),
        "matched_groups": sorted(
            groups.values(),
            key=lambda item: (
                str(item.get("root_name") or ""),
                str(item.get("asset_path") or ""),
                str(item.get("folder_path") or ""),
                str(item.get("type") or ""),
            ),
        ),
        "sample_paths": sample_paths,
        "safety_notes": safety_notes,
        "will_delete_original_media": False,
    }


def _asset_map(conn, asset_ids: list[str]) -> dict[str, dict[str, Any]]:
    if not asset_ids:
        return {}
    placeholders = ",".join("?" for _ in asset_ids)
    rows = rows_to_dicts(
        conn.execute(
            f"""
            SELECT a.asset_id, a.root_id, a.relative_path, a.file_status,
                   r.display_name, r.root_path, r.status
            FROM assets a
            JOIN library_roots r ON r.root_id=a.root_id
            WHERE a.asset_id IN ({placeholders})
            """,
            asset_ids,
        ).fetchall()
    )
    return {row["asset_id"]: row for row in rows}


def _root_map(conn, asset_map: dict[str, dict[str, Any]], jobs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    root_ids = {row["root_id"] for row in asset_map.values() if row.get("root_id")}
    root_ids.update(job.get("root_id") for job in jobs if job.get("root_id"))
    if not root_ids:
        return {}
    ordered = sorted(root_ids)
    placeholders = ",".join("?" for _ in ordered)
    rows = rows_to_dicts(
        conn.execute(
            f"SELECT root_id, display_name, root_path, status FROM library_roots WHERE root_id IN ({placeholders})",
            ordered,
        ).fetchall()
    )
    return {row["root_id"]: row for row in rows}


def _asset_folder(asset: dict[str, Any] | None) -> str:
    if not asset:
        return ""
    normalized = normalize_folder_path(str(asset.get("relative_path") or ""))
    if "/" not in normalized:
        return ""
    return normalized.rsplit("/", 1)[0]


def _artifact_cleanup_type(artifact_type: str) -> str:
    canonical = canonical_artifact_type(artifact_type)
    if canonical == "thumbnail":
        return "thumbnails"
    if canonical == "full_preview":
        return "full_previews"
    if canonical == "adjusted_full_preview":
        return "adjusted_previews"
    if canonical == VIDEO_PROXY_TYPE:
        return "video_proxies"
    if canonical == VIDEO_KEYFRAME_TYPE:
        return "video_keyframes"
    return canonical


def _folder_exists(root: dict[str, Any] | None, folder_path: str) -> bool | None:
    if not root or not root.get("root_path"):
        return None
    try:
        root_path = Path(str(root["root_path"]))
        candidate = root_path / folder_path if folder_path else root_path
        return candidate.exists()
    except OSError:
        return None
