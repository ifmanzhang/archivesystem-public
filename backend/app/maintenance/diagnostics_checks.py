from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
from typing import Any

from backend.app.core.config import Settings
from backend.app.domains.storage.storage_health import storage_health, storage_reconcile, storage_summary
from backend.app.domains.storage.storage_maintenance import database_stats, job_item_stats
from backend.app.domains.storage.storage_readiness import export_readiness_report
from backend.app.domains.video.luts.video_lut_catalog import BUILTIN_LUT_DIR, lut_status
from backend.app.domains.video.video_worker_config import native_video_worker_path
from backend.app.dtos.diagnostics import DiagnosticCheckDto, DiagnosticStatus
from backend.app.infrastructure.openclip.status import compute_status
from backend.app.maintenance.diagnostics_files import _count_matching_files, _path_tree_stats


def _backend_checks(*, settings: Settings, desktop_status: dict[str, Any] | None) -> list[DiagnosticCheckDto]:
    compute = compute_status()
    evidence = [
        f"qdrant_collection={settings.qdrant_collection}",
        f"model_id={settings.model_id}",
        f"embedding_backend={settings.embedding_backend}",
        f"bind={settings.bind_host}:{settings.bind_port}",
    ]
    if desktop_status:
        evidence.append(f"desktop_backend_port={desktop_status.get('backend_port')}")
        evidence.append(f"desktop_qdrant_port={desktop_status.get('qdrant_port')}")
    return [
        _check(
            "backend.status",
            "Backend/API",
            "API 与运行配置",
            "ok",
            "后端已解锁，基础配置可读取。",
            details={
                "unlocked": True,
                "settings": {
                    "qdrant_url": settings.qdrant_url,
                    "qdrant_collection": settings.qdrant_collection,
                    "model_id": settings.model_id,
                    "embedding_backend": settings.embedding_backend,
                    "embedding_dim": settings.embedding_dim,
                    "openclip_worker_process": settings.openclip_worker_process,
                    "bind_host": settings.bind_host,
                    "bind_port": settings.bind_port,
                },
                "compute": compute,
            },
            evidence=evidence,
        )
    ]


def _storage_checks(*, settings: Settings, conn, vector_store: Any, model_id: str, expired_plans: dict[str, int]) -> list[DiagnosticCheckDto]:
    summary = storage_summary(conn)
    health = storage_health(settings, conn, model_id=model_id, qdrant_collection=settings.qdrant_collection)
    db = database_stats(settings, conn)
    jobs = job_item_stats(conn)
    status: DiagnosticStatus = "ok"
    problems: list[str] = []
    if int(health.get("missing_files", 0)) > 0:
        status = "warning"
        problems.append(f"missing_files={health.get('missing_files')}")
    if int(health.get("failed_assets", 0)) > 0:
        status = "warning"
        problems.append(f"failed_assets={health.get('failed_assets')}")
    if int(health.get("missing_vectors", 0)) > 0:
        status = "warning"
        problems.append(f"missing_vectors={health.get('missing_vectors')}")
    if int(db.get("freelist_count", 0)) > 10000:
        status = "warning"
        problems.append(f"freelist_count={db.get('freelist_count')}")
    readiness = export_readiness_report(settings, conn, vector_store, qdrant_collection=settings.qdrant_collection)
    readiness_evidence = [f"expired_cleanup_plans={expired_plans.get('cleanup_plans', 0)}", f"expired_import_preflight_plans={expired_plans.get('import_preflight_plans', 0)}"]
    readiness_evidence.extend(str(item) for item in readiness.get("problems", [])[:6])
    return [
        _check(
            "storage.sqlite",
            "Storage/SQLite",
            "SQLite 与派生数据",
            status,
            "存储摘要可读取。" if not problems else "存储可读取，但存在需要关注的差异。",
            details={"summary": summary, "health": health, "database": db, "job_items": jobs},
            evidence=problems or [f"db_bytes={db.get('db_bytes', 0)}", f"job_items={jobs.get('total', 0)}"],
        ),
        _check(
            "storage.export_readiness",
            "Storage/SQLite",
            "导出准备度",
            readiness["status"],
            "数据库、派生缓存和向量索引边界可审计。" if readiness["status"] == "ok" else "导出前仍有需要整理或确认的缓存/索引状态。",
            details=readiness,
            evidence=readiness_evidence,
        ),
    ]


def _qdrant_checks(*, settings: Settings, conn, vector_store: Any) -> list[DiagnosticCheckDto]:
    try:
        reconcile = storage_reconcile(conn, vector_store, qdrant_collection=settings.qdrant_collection, verify_vectors=False)
    except Exception as exc:
        return [
            _check(
                "qdrant.reconcile",
                "Qdrant",
                "Qdrant collection 差异",
                "error",
                "无法读取 Qdrant collection 列表。",
                details={"error": str(exc)},
                evidence=[str(exc)],
            )
        ]
    status: DiagnosticStatus = "ok"
    evidence: list[str] = []
    if reconcile.get("qdrant_list_error"):
        status = "error"
        evidence.append(str(reconcile["qdrant_list_error"]))
    orphan_collections = reconcile.get("orphan_collections", [])
    if orphan_collections and status != "error":
        status = "warning"
        evidence.append(f"orphan_collections={len(orphan_collections)}")
    if reconcile.get("qdrant_collection_errors") and status != "error":
        status = "warning"
        evidence.append(f"count_errors={len(reconcile.get('qdrant_collection_errors', {}))}")
    return [
        _check(
            "qdrant.collections",
            "Qdrant",
            "collection 与 SQLite 引用",
            status,
            "Qdrant collection 与 SQLite 引用一致。" if status == "ok" else "Qdrant 与 SQLite 存在差异或不可读项。",
            details=reconcile,
            evidence=evidence or [f"collections={len(reconcile.get('qdrant_collections', []))}"],
        )
    ]


def _tool_checks(*, settings: Settings) -> list[DiagnosticCheckDto]:
    tools = [
        ("tools.exiftool", "ExifTool", settings.exiftool_path, ["-ver"]),
        ("tools.ffmpeg", "ffmpeg", settings.ffmpeg_path, ["-version"]),
        ("tools.ffprobe", "ffprobe", settings.ffprobe_path, ["-version"]),
    ]
    return [_tool_check(check_id, label, path, args) for check_id, label, path, args in tools]


def _model_checks(*, settings: Settings) -> list[DiagnosticCheckDto]:
    openclip_dir = settings.openclip_cache_dir
    transnet_dir = settings.transnetv2_model_dir
    hf_home = Path(os.getenv("HF_HOME") or os.getenv("HUGGINGFACE_HUB_CACHE") or (Path.home() / ".cache" / "huggingface")).expanduser()
    checks: list[DiagnosticCheckDto] = []
    for check_id, label, path in [
        ("models.openclip_cache", "OpenCLIP 缓存", openclip_dir),
        ("models.huggingface_cache", "HuggingFace 缓存", hf_home),
        ("models.transnetv2", "TransNetV2 模型", transnet_dir),
    ]:
        if path is None:
            checks.append(_check(check_id, "Models", label, "unknown", "未配置该模型缓存目录。", details={}, evidence=[]))
            continue
        files, bytes_total = _path_tree_stats(path)
        locks = _count_matching_files(path, (".lock", ".incomplete", ".tmp"))
        status: DiagnosticStatus = "ok"
        summary = "模型缓存目录可读取。" if path.exists() else "模型缓存目录尚不存在。"
        if locks:
            status = "warning"
            summary = "模型缓存目录存在锁文件或不完整下载痕迹。"
        checks.append(
            _check(
                check_id,
                "Models",
                label,
                status,
                summary,
                details={"path": str(path), "exists": path.exists(), "files": files, "bytes": bytes_total, "stale_locks_or_incomplete": locks},
                evidence=[f"path={path}", f"files={files}", f"stale_locks_or_incomplete={locks}"],
            )
        )
    return checks


def _video_checks(*, settings: Settings) -> list[DiagnosticCheckDto]:
    worker = native_video_worker_path()
    mpv = _mpv_path()
    luts = lut_status(settings.video_lut_dir)
    builtin_lut_files = len(list(BUILTIN_LUT_DIR.rglob("*.cube"))) if BUILTIN_LUT_DIR.exists() else 0
    return [
        _check(
            "video.native_worker",
            "Video",
            "native worker",
            "ok" if worker.exists() else "warning",
            "native worker 可用。" if worker.exists() else "native worker exe 不存在，视频处理会回退或失败。",
            details={"path": str(worker), "exists": worker.exists()},
            evidence=[str(worker)],
        ),
        _check(
            "video.mpv",
            "Video",
            "mpv 播放器",
            "ok" if mpv and mpv.exists() else "warning",
            "mpv 可用。" if mpv and mpv.exists() else "未发现 mpv.exe，桌面原生播放不可用。",
            details={"path": str(mpv) if mpv else None, "exists": bool(mpv and mpv.exists())},
            evidence=[str(mpv) if mpv else "mpv.exe not found"],
        ),
        _check(
            "video.luts",
            "Video",
            "LUT 规则与文件",
            "ok" if luts.get("lut_files", 0) or builtin_lut_files else "warning",
            "LUT 目录和规则可读取。" if luts.get("lut_files", 0) or builtin_lut_files else "未发现 LUT 文件。",
            details={"status": luts, "builtin_lut_dir": str(BUILTIN_LUT_DIR), "builtin_lut_files": builtin_lut_files},
            evidence=[f"rules={luts.get('rules', 0)}", f"lut_files={luts.get('lut_files', 0)}", f"builtin_lut_files={builtin_lut_files}"],
        ),
    ]


def _desktop_check(desktop_status: dict[str, Any]) -> DiagnosticCheckDto:
    backend_ready = bool(desktop_status.get("backend_ready"))
    qdrant_ready = bool(desktop_status.get("qdrant_ready"))
    status: DiagnosticStatus = "ok" if backend_ready and qdrant_ready else "warning"
    return _check(
        "desktop.service_status",
        "Desktop",
        "桌面服务状态",
        status,
        "桌面运行时报告 backend 与 Qdrant 均可用。" if status == "ok" else "桌面运行时报告存在未就绪服务。",
        details=desktop_status,
        evidence=[
            f"backend_port={desktop_status.get('backend_port')}",
            f"qdrant_port={desktop_status.get('qdrant_port')}",
            f"log_dir={desktop_status.get('log_dir')}",
        ],
    )


def _tool_check(check_id: str, label: str, configured_path: Path | None, version_args: list[str]) -> DiagnosticCheckDto:
    command = _resolve_tool_command(configured_path)
    details = {"configured_path": str(configured_path) if configured_path else None, "resolved_command": command}
    if not command:
        return _check(
            check_id,
            "Tools",
            label,
            "warning",
            f"{label} 未找到。",
            details=details,
            evidence=[str(configured_path) if configured_path else "not configured"],
        )
    try:
        completed = subprocess.run([command, *version_args], capture_output=True, text=True, timeout=3, check=False)
    except subprocess.TimeoutExpired:
        return _check(check_id, "Tools", label, "warning", f"{label} 版本检查超时。", details=details, evidence=[command, "timeout"])
    except OSError as exc:
        return _check(check_id, "Tools", label, "warning", f"{label} 无法执行。", details={**details, "error": str(exc)}, evidence=[command, str(exc)])
    output = (completed.stdout or completed.stderr or "").splitlines()
    if completed.returncode != 0:
        return _check(
            check_id,
            "Tools",
            label,
            "warning",
            f"{label} 可找到但版本检查返回非零状态。",
            details={**details, "returncode": completed.returncode},
            evidence=[command, *(output[:2] or [f"returncode={completed.returncode}"])],
        )
    return _check(
        check_id,
        "Tools",
        label,
        "ok",
        f"{label} 可执行。",
        details={**details, "returncode": completed.returncode},
        evidence=[command, *(output[:2] or ["version command ok"])],
    )


def _overall_status(checks: list[DiagnosticCheckDto]) -> DiagnosticStatus:
    statuses = [check.get("status", "unknown") for check in checks]
    if "error" in statuses:
        return "error"
    if "warning" in statuses:
        return "warning"
    if "unknown" in statuses:
        return "unknown"
    return "ok"


def _check(
    check_id: str,
    category: str,
    label: str,
    status: DiagnosticStatus,
    summary: str,
    *,
    details: dict[str, Any],
    evidence: list[str],
) -> DiagnosticCheckDto:
    return {
        "id": check_id,
        "category": category,
        "label": label,
        "status": status,
        "summary": summary,
        "details": details,
        "evidence": evidence,
    }


def _resolve_tool_command(path: Path | None) -> str | None:
    if path is None:
        return None
    text = str(path)
    if path.exists():
        return text
    discovered = shutil.which(text)
    if discovered:
        return discovered
    if path.name:
        discovered = shutil.which(path.name)
        if discovered:
            return discovered
    return None


def _mpv_path() -> Path | None:
    configured_dir = os.getenv("ARCHIVE_MPV_DIR")
    if configured_dir:
        candidate = Path(configured_dir).expanduser().resolve() / "mpv.exe"
        if candidate.exists():
            return candidate
    repo_root = Path(__file__).resolve().parents[3]
    candidates = [
        repo_root / "tools" / "mpv" / "mpv.exe",
        repo_root / "tools" / "mpv.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate.resolve()
    discovered = shutil.which("mpv.exe") or shutil.which("mpv")
    return Path(discovered).resolve() if discovered else candidates[0].resolve()
