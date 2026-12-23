from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.app.core.config import Settings
from backend.app.core.path_utils import canonical_artifact_type
from backend.app.domains.jobs.runtime.status import ACTIVE_JOB_STATUSES, PROCESSING_JOB_KINDS
from backend.app.domains.storage.storage_artifact_readiness import (
    EXPORTABLE_ARTIFACT_TYPES,
    derived_file_exists,
    derived_file_size,
)

def content_summary(
    settings: Settings,
    *,
    artifacts: list[dict[str, Any]],
    vector_collections: list[dict[str, Any]],
    config_files: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    db_bytes = settings.db_path.stat().st_size if settings.db_path.exists() else 0
    vector_points = sum(int(item.get("points") or 0) for item in vector_collections)
    vector_bytes = vector_points * int(settings.embedding_dim) * 4
    config_bytes = sum(int(item.get("bytes") or 0) for item in config_files)
    derived_bytes = sum(int(item.get("size_bytes") or 0) for item in artifacts)
    return [
        {"category": "database", "label": "SQLite 快照", "files": 1 if db_bytes else 0, "bytes": db_bytes},
        {"category": "derived", "label": "派生缓存", "files": len(artifacts), "bytes": derived_bytes},
        {"category": "vectors", "label": "Qdrant 向量快照", "files": len(vector_collections), "bytes": vector_bytes, "points": vector_points},
        {"category": "config", "label": "配置与 LUT", "files": len(config_files) + 1, "bytes": config_bytes},
    ]


def exportable_artifacts(settings: Settings, conn) -> list[dict[str, Any]]:
    derived_root_text = str(settings.derived_dir.resolve())
    rows = conn.execute(
        """
        SELECT artifact_id, asset_id, artifact_type,
               COALESCE(artifact_path, relative_path) AS artifact_path,
               source_content_signature, cache_version, export_policy, size_bytes
        FROM derived_artifacts
        WHERE COALESCE(export_policy, 'rebuildable') <> 'exclude'
        ORDER BY artifact_id
        """
    ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        artifact_type = canonical_artifact_type(str(row["artifact_type"] or ""))
        if artifact_type not in EXPORTABLE_ARTIFACT_TYPES:
            continue
        relative = str(row["artifact_path"] or "").replace("\\", "/").lstrip("/")
        if not relative:
            continue
        if not derived_file_exists(derived_root_text, relative):
            continue
        size = int(row["size_bytes"] or 0)
        if size <= 0:
            size = derived_file_size(derived_root_text, relative)
        result.append(
            {
                "artifact_id": row["artifact_id"],
                "asset_id": row["asset_id"],
                "artifact_type": artifact_type,
                "artifact_path": relative,
                "size_bytes": size,
                "source_content_signature": row["source_content_signature"],
                "cache_version": row["cache_version"],
                "export_policy": row["export_policy"],
            }
        )
    return result


def vector_collections(conn) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT qdrant_collection, COUNT(*) AS points
        FROM embeddings
        WHERE status='active' AND qdrant_collection IS NOT NULL
        GROUP BY qdrant_collection
        ORDER BY qdrant_collection
        """
    ).fetchall()
    return [{"collection": row["qdrant_collection"], "points": int(row["points"] or 0)} for row in rows]


def config_files(settings: Settings, repo_root: Path) -> list[dict[str, Any]]:
    files: list[dict[str, Any]] = []
    for source, target, category in [
        (repo_root / "config" / "qdrant.yaml", "config/qdrant.yaml", "config"),
        (repo_root / "config" / "video_luts_manifest.json", "config/video_luts_manifest.json", "config"),
    ]:
        if source.is_file():
            files.append({"source": str(source), "target": target, "category": category, "bytes": source.stat().st_size})
    if settings.video_lut_dir and settings.video_lut_dir.exists():
        for path in sorted(settings.video_lut_dir.rglob("*")):
            if path.is_file():
                relative = path.relative_to(settings.video_lut_dir).as_posix()
                files.append({"source": str(path), "target": f"luts/user/{relative}", "category": "luts", "bytes": path.stat().st_size})
    return files


def package_signature(
    settings: Settings,
    conn,
    *,
    artifacts: list[dict[str, Any]],
    vector_collections: list[dict[str, Any]],
) -> dict[str, Any]:
    migration = conn.execute("SELECT COUNT(*) AS count, MAX(version) AS max_version FROM schema_migrations").fetchone()
    db_schema = conn.execute("SELECT COUNT(*) AS count FROM sqlite_master WHERE type IN ('table','index','trigger','view')").fetchone()
    artifact_rows = len(artifacts)
    artifact_bytes = sum(int(item.get("size_bytes") or 0) for item in artifacts)
    vector_points = sum(int(item.get("points") or 0) for item in vector_collections)
    return {
        "db_path": str(settings.db_path),
        "schema_objects": int(db_schema["count"] or 0),
        "migration_count": int(migration["count"] or 0),
        "max_migration": int(migration["max_version"] or 0),
        "artifact_files": artifact_rows,
        "artifact_bytes": artifact_bytes,
        "vector_points": vector_points,
        "qdrant_collection": settings.qdrant_collection,
    }


def active_job_counts(conn) -> dict[str, int]:
    statuses = tuple(sorted(ACTIVE_JOB_STATUSES))
    placeholders = ",".join("?" for _ in statuses)
    rows = conn.execute(
        f"""
        SELECT job_kind, COUNT(*) AS count
        FROM jobs
        WHERE status IN ({placeholders})
        GROUP BY job_kind
        """,
        statuses,
    ).fetchall()
    counts = {str(row["job_kind"]): int(row["count"] or 0) for row in rows}
    cleanup = conn.execute("SELECT COUNT(*) AS count FROM cleanup_plans WHERE status IN ('pending', 'executing')").fetchone()
    return {
        "scan_jobs": sum(counts.get(kind, 0) for kind in PROCESSING_JOB_KINDS),
        "copy_jobs": counts.get("copy_verify", 0),
        "runtime_jobs": sum(count for kind, count in counts.items() if kind not in PROCESSING_JOB_KINDS and kind != "copy_verify"),
        "cleanup_plans": int(cleanup["count"] or 0),
    }


def package_warnings(readiness: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    if readiness.get("status") == "warning":
        warnings.extend(str(item) for item in readiness.get("problems", []))
    return warnings
