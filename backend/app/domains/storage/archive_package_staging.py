from __future__ import annotations

from pathlib import Path
import json
import shutil
import sqlite3
from typing import Any

from backend.app.core.config import Settings
from backend.app.domains.storage.archive_package_manifest import file_manifest_item, write_json


def stage_archive_package(settings: Settings, conn, vector_store: Any, *, payload: dict[str, Any], staging: Path) -> list[dict[str, Any]]:
    files: list[dict[str, Any]] = []
    db_target = staging / "database" / "archive.db"
    db_target.parent.mkdir(parents=True, exist_ok=True)
    conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
    target = sqlite3.connect(str(db_target))
    try:
        conn.backup(target)
    finally:
        target.close()
    files.append(file_manifest_item(staging, db_target, category="database"))

    for artifact in payload.get("artifacts", []):
        relative = str(artifact.get("artifact_path") or "").replace("\\", "/").lstrip("/")
        if not relative:
            continue
        source = settings.derived_dir / relative
        if not source.is_file():
            raise ValueError(f"derived cache file missing: {relative}")
        target_path = staging / "derived" / relative
        copy_file(source, target_path)
        files.append(file_manifest_item(staging, target_path, category="derived", metadata={"artifact_id": artifact.get("artifact_id"), "artifact_type": artifact.get("artifact_type")}))

    for collection in payload.get("vector_collections", []):
        target_path = staging / "vectors" / f"{safe_name(collection['collection'])}.jsonl"
        target_path.parent.mkdir(parents=True, exist_ok=True)
        points = write_vector_snapshot(vector_store, collection["collection"], target_path)
        files.append(file_manifest_item(staging, target_path, category="vectors", metadata={"collection": collection["collection"], "points": points}))

    settings_summary = staging / "config" / "settings_summary.json"
    write_json(settings_summary, settings_summary_payload(settings))
    files.append(file_manifest_item(staging, settings_summary, category="config"))
    for config_file in payload.get("config_files", []):
        source = Path(config_file["source"])
        if not source.is_file():
            continue
        target_path = staging / config_file["target"]
        copy_file(source, target_path)
        files.append(file_manifest_item(staging, target_path, category=config_file.get("category", "config")))
    return files


def write_vector_snapshot(vector_store: Any, collection: str, target: Path) -> int:
    offset = None
    points = 0
    with target.open("w", encoding="utf-8", newline="\n") as handle:
        while True:
            page = vector_store.scroll_vectors(collection, limit=512, offset=offset)
            for point in page.points:
                handle.write(json.dumps(point, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
                points += 1
            if page.next_page_offset is None:
                break
            offset = page.next_page_offset
    return points


def copy_file(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def settings_summary_payload(settings: Settings) -> dict[str, Any]:
    return {
        "app_data": str(settings.app_data),
        "qdrant_url": settings.qdrant_url,
        "qdrant_collection": settings.qdrant_collection,
        "embedding_dim": settings.embedding_dim,
        "model_id": settings.model_id,
        "embedding_backend": settings.embedding_backend,
        "openclip_model_name": settings.openclip_model_name,
        "openclip_pretrained": settings.openclip_pretrained,
        "video_lut_dir": str(settings.video_lut_dir) if settings.video_lut_dir else None,
    }


def safe_name(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in {"-", "_", "."} else "_" for ch in value)
