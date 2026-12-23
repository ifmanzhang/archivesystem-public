from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
from typing import Any

from backend.app.core.config import Settings
from backend.app.domains.storage.archive_package_constants import (
    ARCHIVE_PACKAGE_COMPRESSION,
    ARCHIVE_PACKAGE_MANIFEST_VERSION,
)


def manifest(settings: Settings, *, plan: Any, payload: dict[str, Any], files: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "manifest_version": ARCHIVE_PACKAGE_MANIFEST_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "app": "ArchiveSystem",
        "compression": ARCHIVE_PACKAGE_COMPRESSION,
        "encrypted": bool(payload.get("encrypted")),
        "encryption_mode": str(payload.get("encryption_mode") or "none"),
        "package_name": payload.get("package_name"),
        "plan_id": plan["plan_id"],
        "plan_hash": plan["plan_hash"],
        "model_id": settings.model_id,
        "qdrant_collection": settings.qdrant_collection,
        "contents": payload.get("contents", []),
        "signature": payload.get("signature", {}),
        "files": files,
    }


def write_package_report(settings: Settings, *, manifest: dict[str, Any], package_path: Path, sevenzip_output: str) -> Path:
    reports_dir = settings.reports_dir / "archive_packages"
    reports_dir.mkdir(parents=True, exist_ok=True)
    report_path = reports_dir / f"{Path(str(manifest.get('package_name') or package_path.name)).stem}.json"
    report = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "package_path": str(package_path),
        "package_bytes": package_path.stat().st_size if package_path.exists() else 0,
        "manifest": manifest,
        "sevenzip_output": sevenzip_output[-4000:],
    }
    write_json(report_path, report)
    return report_path


def file_manifest_item(staging: Path, path: Path, *, category: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "path": path.relative_to(staging).as_posix(),
        "category": category,
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "metadata": metadata or {},
    }


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def restore_summary(manifest: dict[str, Any] | None) -> dict[str, Any]:
    if not manifest:
        return {}
    return {
        "package_name": manifest.get("package_name"),
        "created_at": manifest.get("created_at"),
        "contents": manifest.get("contents", []),
        "files": len(manifest.get("files") or []),
        "model_id": manifest.get("model_id"),
        "qdrant_collection": manifest.get("qdrant_collection"),
    }
