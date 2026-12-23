from __future__ import annotations

from typing import Any

from backend.app.core.config import Settings
from backend.app.domains.storage.storage_health import storage_reconcile
from backend.app.domains.storage.storage_maintenance import database_stats, job_item_stats
from backend.app.dtos.diagnostics import DiagnosticActionDto, DiagnosticActionPlanDto
from backend.app.maintenance.diagnostics_derived_cleanup import (
    DERIVED_CLEANUP_DIRS,
    _unused_derived_files,
    _unused_file_groups,
    _unused_file_type_totals,
    _unused_temp_video_proxy_files,
    normalized_diagnostic_cleanup_types,
)
from backend.app.maintenance.diagnostics_model_cache import (
    _model_cache_plan_targets,
    _model_cache_review_group,
    _model_cache_type_totals,
)
from backend.app.maintenance.diagnostics_plan_store import _new_diagnostic_plan


def diagnostic_actions() -> list[DiagnosticActionDto]:
    return [
        {
            "action_id": "run_storage_maintenance",
            "label": "运行存储维护",
            "destructive": True,
            "summary": "只压缩历史任务并整理 SQLite 空间，不删除缓存文件。",
            "enabled": True,
        },
        {
            "action_id": "cleanup_derived_data",
            "label": "清理未使用缓存文件",
            "destructive": True,
            "summary": "只清理 SQLite 当前没有引用的派生文件和临时运行残留。",
            "enabled": True,
        },
        {
            "action_id": "delete_orphan_qdrant_collections",
            "label": "删除孤儿 Qdrant collection",
            "destructive": True,
            "summary": "只删除当前 SQLite 没有引用的 Qdrant collection，执行前会重新校验计划哈希。",
            "enabled": True,
        },
        {
            "action_id": "reset_model_cache",
            "label": "重置模型缓存",
            "destructive": True,
            "summary": "删除允许范围内的 OpenCLIP 缓存目录和 TransNetV2 模型目录。",
            "enabled": True,
        },
    ]


def plan_storage_maintenance(
    *,
    settings: Settings,
    conn,
    vacuum: bool = False,
) -> DiagnosticActionPlanDto:
    db = database_stats(settings, conn)
    jobs = job_item_stats(conn)
    payload = {
        "action_id": "run_storage_maintenance",
        "options": {
            "keep_recent_jobs": 30,
            "checkpoint": True,
            "vacuum": bool(vacuum),
            "cleanup_temp_video_proxies": False,
            "cleanup_legacy_video_proxies": False,
        },
        "matched": {
            "job_items": int(jobs.get("total", 0)),
            "wal_bytes": int(db.get("wal_bytes", 0)),
            "shm_bytes": int(db.get("shm_bytes", 0)),
            "free_pages_bytes": int(db.get("free_pages_bytes", 0)),
        },
    }
    review = {
        "matched_types": [
            {"type": "job_history", "label": "历史任务明细", "items": int(jobs.get("total", 0)), "bytes": 0},
            {"type": "sqlite_wal", "label": "SQLite WAL/SHM/free pages", "items": 1, "bytes": int(db.get("wal_bytes", 0)) + int(db.get("shm_bytes", 0)) + int(db.get("free_pages_bytes", 0))},
        ],
        "matched_groups": [
            {
                "type": "storage_maintenance",
                "type_label": "存储维护",
                "folder_path": "",
                "items": int(jobs.get("total", 0)) + 1,
                "bytes": int(db.get("wal_bytes", 0)) + int(db.get("shm_bytes", 0)) + int(db.get("free_pages_bytes", 0)),
                "sample_asset_paths": [],
                "sample_artifact_paths": [],
            }
        ],
        "sample_paths": [],
        "safety_notes": [
            "不会删除原始素材文件。",
            "不会删除缩略图、预览、视频代理、关键帧或模型缓存文件。",
            "历史任务压缩只删除旧 item 明细，保留任务摘要。",
            "SQLite checkpoint/VACUUM 只整理数据库空间。",
        ],
        "will_delete_original_media": False,
    }
    return _new_diagnostic_plan(
        settings=settings,
        action_id="run_storage_maintenance",
        destructive=True,
        summary="将压缩历史任务并整理 SQLite 空间；不会删除任何缓存文件或原始素材。",
        matched_items=int(jobs.get("total", 0)) + 1,
        matched_bytes=int(db.get("wal_bytes", 0)) + int(db.get("shm_bytes", 0)) + int(db.get("free_pages_bytes", 0)),
        payload=payload,
        review=review,
    )


def plan_unused_derived_data(
    *,
    settings: Settings,
    conn,
    types: list[str] | None = None,
) -> DiagnosticActionPlanDto:
    cleanup_types = [item for item in normalized_diagnostic_cleanup_types(types) if item in DERIVED_CLEANUP_DIRS]
    files = _unused_derived_files(settings, conn, cleanup_types)
    if "video_proxies" in cleanup_types:
        files.extend(_unused_temp_video_proxy_files(settings))
    matched_types = _unused_file_type_totals(files)
    groups = _unused_file_groups(files)
    sample_paths = [str(item["path"]) for item in files[:12]]
    payload = {
        "action_id": "cleanup_derived_data",
        "types": cleanup_types,
        "files": [
            {
                "type": item["type"],
                "root": item.get("root", "derived"),
                "relative_path": item["relative_path"],
                "path": str(item["path"]),
                "bytes": item["bytes"],
            }
            for item in files
        ],
    }
    review = {
        "matched_types": matched_types,
        "matched_groups": groups,
        "sample_paths": sample_paths,
        "safety_notes": [
            "不会删除原始素材文件。",
            "只删除 SQLite derived_artifacts 当前没有引用的派生文件。",
            "临时运行残留只来自 archive_data/temp/video_proxies，执行前仍要求没有活动任务。",
            "正常缩略图、预览、视频代理、关键帧缓存会保留；需要主动重置时请使用“清理”Tab 的确认式清理。",
            "向量/Qdrant 与历史任务不在此动作中处理，分别使用 Qdrant 孤儿清理和存储维护。",
        ],
        "will_delete_original_media": False,
    }
    return _new_diagnostic_plan(
        settings=settings,
        action_id="cleanup_derived_data",
        destructive=True,
        summary="将清理 SQLite 未引用的派生缓存和临时运行残留；不会删除正常使用中的缓存或原始素材。",
        matched_items=len(files),
        matched_bytes=sum(int(item["bytes"]) for item in files),
        payload=payload,
        review=review,
    )


def plan_orphan_qdrant_collections(
    *,
    settings: Settings,
    conn,
    vector_store: Any,
) -> DiagnosticActionPlanDto:
    reconcile = storage_reconcile(conn, vector_store, qdrant_collection=settings.qdrant_collection, verify_vectors=False)
    orphan_collections = sorted(reconcile.get("orphan_collections", []))
    point_estimates = reconcile.get("orphan_point_estimates", {})
    payload = {
        "action_id": "delete_orphan_qdrant_collections",
        "orphan_collections": orphan_collections,
        "point_estimates": {collection: int(point_estimates.get(collection, 0) or 0) for collection in orphan_collections},
    }
    review = {
        "matched_types": [
            {
                "type": "qdrant_collections",
                "label": "孤儿 Qdrant collection",
                "items": len(orphan_collections),
                "bytes": 0,
            }
        ],
        "matched_groups": [
            {
                "type": "qdrant_collection",
                "type_label": "孤儿 Qdrant collection",
                "folder_path": "",
                "items": int(point_estimates.get(collection, 0) or 0),
                "bytes": 0,
                "collection": collection,
                "sample_asset_paths": [],
                "sample_artifact_paths": [collection],
            }
            for collection in orphan_collections
        ],
        "sample_paths": orphan_collections[:12],
        "safety_notes": [
            "只删除当前 SQLite 没有引用的 Qdrant collection。",
            "执行前会重新计算孤儿 collection 并校验 plan_hash。",
            "不会删除 SQLite 记录或原始素材文件。",
        ],
        "will_delete_original_media": False,
    }
    return _new_diagnostic_plan(
        settings=settings,
        action_id="delete_orphan_qdrant_collections",
        destructive=True,
        summary=f"将删除 {len(orphan_collections)} 个 SQLite 未引用的 Qdrant collection。",
        matched_items=len(orphan_collections),
        matched_bytes=0,
        payload=payload,
        review=review,
    )


def plan_model_cache_reset(*, settings: Settings) -> DiagnosticActionPlanDto:
    payload_targets = _model_cache_plan_targets(settings)
    selectable_targets = [item for item in payload_targets if item.get("selectable")]
    matched_bytes = sum(int(item.get("bytes", 0) or 0) for item in selectable_targets)
    payload = {"action_id": "reset_model_cache", "targets": payload_targets}
    review = {
        "matched_types": _model_cache_type_totals(payload_targets),
        "matched_groups": [_model_cache_review_group(item) for item in payload_targets],
        "sample_paths": [str(item["path"]) for item in payload_targets],
        "safety_notes": [
            "只删除勾选的 OpenCLIP/TransNetV2 模型缓存单元。",
            "OpenCLIP 的 blob、ref、snapshot link 会作为同一个模型仓库删除，不拆开删除单个内部文件。",
            "不会删除原始素材、archive.db 或 tools 下外部工具。",
            "后续使用相关模型时可能需要重新下载或重建缓存。",
        ],
        "will_delete_original_media": False,
    }
    return _new_diagnostic_plan(
        settings=settings,
        action_id="reset_model_cache",
        destructive=True,
        summary=f"将重置 {len(selectable_targets)} 个可选模型缓存单元；仅限允许的模型缓存路径。",
        matched_items=len(selectable_targets),
        matched_bytes=matched_bytes,
        payload=payload,
        review=review,
    )
