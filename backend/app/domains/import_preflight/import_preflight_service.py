from __future__ import annotations

import hashlib
import json
import sqlite3
import time
import calendar
from pathlib import Path
from typing import Any, Callable

from backend.app.core.background_work import schedule_background_work
from backend.app.core.ids import new_id
from backend.app.core.security import relative_to_root, resolve_directory
from backend.app.domains.import_preflight.import_preflight_preview_cache import (
    cached_raw_preview_file,
    cleanup_plan_preview_cache,
    cleanup_preview_cache as cleanup_preview_cache_dir,
)
from backend.app.domains.import_preflight.import_preflight_response import (
    CATEGORY_LABELS,
    PLAN_GROUP_SAMPLE_LIMIT,
    plan_group_response,
    plan_response,
)
from backend.app.domains.import_preflight.import_preflight_scan import directory_signature, scan_preflight_items
from backend.app.domains.jobs.plan_runtime import failed_item_from_error, finish_plan_runtime_job, start_plan_runtime_job
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.domains.roots.root_lifecycle_service import add_root as add_library_root
from backend.app.dtos.import_preflight import ImportPreflightExecuteDto, ImportPreflightGroupDto, ImportPreflightPlanDto
from backend.app.infrastructure.sqlite.transactions import transaction
from backend.app.media_types import RAW_EXTENSIONS


IMPORTABLE_CATEGORIES = {"new", "changed"}
DIRECT_PREVIEW_FORMATS = {"jpg", "jpeg", "png", "webp", "gif", "avif", "bmp"}
RAW_PREVIEW_FORMATS = {suffix.lstrip(".") for suffix in RAW_EXTENSIONS}


class ImportPreflightService:
    def __init__(
        self,
        *,
        settings,
        lock,
        require_conn: Callable[[], sqlite3.Connection],
    ) -> None:
        self.settings = settings
        self._lock = lock
        self.require_conn = require_conn

    def create_plan(
        self,
        *,
        root_path: str,
        media_types: list[str] | None = None,
        include_jpegs: bool = False,
        dedupe_strategy: str = "fast",
    ) -> ImportPreflightPlanDto:
        selected_path = resolve_directory(root_path)
        normalized_media_types = _normalize_media_types(media_types)
        normalized_strategy = _normalize_strategy(dedupe_strategy)
        with self._lock:
            conn = self.require_conn()
            target = _target_root(conn, selected_path)
            existing_assets = _load_existing_assets(conn)
            items, signature = scan_preflight_items(
                selected_path=selected_path,
                target=target,
                media_types=normalized_media_types,
                include_jpegs=include_jpegs,
                dedupe_strategy=normalized_strategy,
                existing_assets=existing_assets,
            )
            plan_payload = {
                "root_path": str(selected_path),
                "target_root_id": target.get("root_id"),
                "target_root_path": target.get("root_path"),
                "media_types": normalized_media_types,
                "include_jpegs": bool(include_jpegs),
                "dedupe_strategy": normalized_strategy,
                "directory_signature": signature,
                "items": [
                    {
                        "category": item["category"],
                        "source_relative_path": item["source_relative_path"],
                        "target_relative_path": item["target_relative_path"],
                        "size_bytes": item["size_bytes"],
                        "mtime_ns": item["mtime_ns"],
                        "content_signature": item.get("content_signature"),
                    }
                    for item in items
                ],
            }
            plan_hash = _stable_hash(plan_payload)
            plan_id = new_id()
            expires_at = _expires_at()
            totals = _totals(items)
            with transaction(conn, mode="IMMEDIATE"):
                conn.execute(
                    """
                    INSERT INTO import_preflight_plans(
                      plan_id, plan_hash, status, root_path, target_root_id, target_root_path,
                      media_types_json, include_jpegs, dedupe_strategy, directory_signature,
                      totals_json, expires_at
                    )
                    VALUES (?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        plan_id,
                        plan_hash,
                        str(selected_path),
                        target.get("root_id"),
                        target.get("root_path"),
                        json.dumps(normalized_media_types, ensure_ascii=False),
                        1 if include_jpegs else 0,
                        normalized_strategy,
                        signature,
                        json.dumps(totals, ensure_ascii=False, sort_keys=True),
                        expires_at,
                    ),
                )
                _insert_items(conn, plan_id, items)
                return plan_response(conn, plan_id)

    def execute_plan(
        self,
        *,
        plan_id: str,
        plan_hash: str,
        update_changed_files: bool,
        jobs,
        imports,
        run_detached: Callable[[str, Callable[[], None]], None],
    ) -> ImportPreflightExecuteDto:
        with self._lock:
            conn = self.require_conn()
            plan = conn.execute("SELECT * FROM import_preflight_plans WHERE plan_id=?", (plan_id,)).fetchone()
            if not plan:
                raise ValueError("import preflight plan not found")
            if plan["plan_hash"] != plan_hash:
                raise ValueError("import preflight plan hash mismatch")
            if plan["status"] != "pending":
                raise ValueError("import preflight plan is not executable")
            if _is_expired(plan["expires_at"]):
                with transaction(conn, mode="IMMEDIATE"):
                    conn.execute(
                        "UPDATE import_preflight_plans SET status='expired', finished_at=CURRENT_TIMESTAMP WHERE plan_id=?",
                        (plan_id,),
                    )
                raise ValueError("import preflight plan expired")

            root_path = resolve_directory(plan["root_path"])
            signature = directory_signature(root_path)
            if signature != plan["directory_signature"]:
                raise ValueError("import directory changed; regenerate the preflight plan")

            rows = conn.execute(
                """
                SELECT *
                FROM import_preflight_items
                WHERE plan_id=?
                  AND category IN ('new', 'changed')
                ORDER BY source_relative_path
                """,
                (plan_id,),
            ).fetchall()
            allowed_categories = {"new"}
            if update_changed_files:
                allowed_categories.add("changed")
            allowed_paths = [row["target_relative_path"] for row in rows if row["category"] in allowed_categories]
            changed_count = len([row for row in rows if row["category"] == "changed"])
            updated_files = changed_count if update_changed_files else 0
            skipped_files = int(json.loads(plan["totals_json"]).get("total_items", 0)) - len(allowed_paths)

            root_id = plan["target_root_id"]
            if allowed_paths and not root_id:
                root = add_library_root(settings=self.settings, lock=self._lock, require_conn=self.require_conn, path=plan["root_path"])
                root_id = root["root_id"]
            elif root_id:
                root_row = conn.execute("SELECT root_id, root_path FROM library_roots WHERE root_id=?", (root_id,)).fetchone()
                if not root_row:
                    raise ValueError("target root not found")
                if not Path(root_row["root_path"]).exists():
                    raise ValueError("target root is offline")

            if not allowed_paths:
                with transaction(conn, mode="IMMEDIATE"):
                    conn.execute(
                        "UPDATE import_preflight_plans SET status='completed', finished_at=CURRENT_TIMESTAMP WHERE plan_id=?",
                        (plan_id,),
                    )
                self._cleanup_plan_preview_cache(plan_id)
                return {
                    "queued": False,
                    "root_id": root_id,
                    "job_id": None,
                    "plan_id": plan_id,
                    "plan_hash": plan_hash,
                    "status": "completed",
                    "imported_files": 0,
                    "updated_files": 0,
                    "skipped_files": max(0, skipped_files),
                    "message": "没有需要导入的文件。",
                }

            with transaction(conn, mode="IMMEDIATE"):
                jobs.ensure_no_active_root_jobs(root_id)
                job = jobs.create_processing_job(root_id, job_type="scan", phase="planning")
                progress = {
                    "import_preflight_plan_id": plan_id,
                    "import_preflight_allowed_files": len(allowed_paths),
                    "import_preflight_update_changed_files": bool(update_changed_files),
                }
                runtime = JobRuntimeService(conn)
                if runtime.job_exists(job["job_id"]):
                    runtime.configure_job(
                        job["job_id"],
                        progress=progress,
                        scope={"import_preflight_plan_id": plan_id, "root_path": plan["root_path"]},
                        actor="import-preflight",
                    )
                conn.execute(
                    "UPDATE import_preflight_plans SET status='executing', started_at=CURRENT_TIMESTAMP WHERE plan_id=?",
                    (plan_id,),
                )
                start_plan_runtime_job(
                    conn,
                    job_id=plan_id,
                    job_kind="import_preflight",
                    phase="executing",
                    root_id=root_id,
                    scope={"plan_id": plan_id, "scan_job_id": job["job_id"], "root_path": plan["root_path"]},
                    options={"update_changed_files": bool(update_changed_files), "allowed_files": len(allowed_paths)},
                    progress=progress,
                )

        self._cleanup_plan_preview_cache(plan_id)
        allowed_set = set(allowed_paths)

        def run_scan() -> None:
            try:
                result = imports.scan_root(
                    root_id,
                    job_id=job["job_id"],
                    extract_metadata=False,
                    include_jpegs=True,
                    allowed_relative_paths=allowed_set,
                )
                self._finish_plan(plan_id, str(result.get("status") or "completed"), None)
            except Exception as exc:
                jobs.mark_failed(job["job_id"], exc)
                self._finish_plan(plan_id, "failed", str(exc))
                raise

        def fail_schedule(exc: Exception) -> None:
            jobs.mark_failed(job["job_id"], exc)
            self._finish_plan(plan_id, "failed", str(exc))

        schedule_background_work(
            run_detached,
            "import-preflight-scan",
            run_scan,
            on_schedule_error=fail_schedule,
        )
        return {
            "queued": True,
            "root_id": root_id,
            "job_id": job["job_id"],
            "plan_id": plan_id,
            "plan_hash": plan_hash,
            "status": "executing",
            "imported_files": len(allowed_paths),
            "updated_files": updated_files,
            "skipped_files": max(0, skipped_files),
            "message": "已按预检计划开始导入。",
        }

    def _finish_plan(self, plan_id: str, status: str, error_message: str | None) -> None:
        with self._lock:
            conn = self.require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                conn.execute(
                    """
                    UPDATE import_preflight_plans
                    SET status=?,
                        finished_at=CURRENT_TIMESTAMP,
                        error_message=?
                    WHERE plan_id=?
                    """,
                    (status, error_message, plan_id),
                )
                finish_plan_runtime_job(
                    conn,
                    job_id=plan_id,
                    status=status,
                    phase=status,
                    error_message=error_message,
                    failed_items=([failed_item_from_error(kind="import_preflight", item_id=plan_id, error=error_message)] if error_message else []),
                )

    def item_preview_file(self, item_id: str) -> tuple[Path, str] | None:
        with self._lock:
            conn = self.require_conn()
            row = conn.execute(
                """
                SELECT i.item_id, i.plan_id, i.absolute_path, i.media_type, i.file_format, p.expires_at
                FROM import_preflight_items i
                JOIN import_preflight_plans p ON p.plan_id=i.plan_id
                WHERE i.item_id=?
                """,
                (item_id,),
            ).fetchone()
            if not row:
                raise ValueError("import preflight item not found")
        if _is_expired(row["expires_at"]):
            self._cleanup_plan_preview_cache(str(row["plan_id"]))
            return None
        if row["media_type"] != "image":
            return None
        file_format = str(row["file_format"] or "").lower()
        path = Path(row["absolute_path"])
        if not path.exists() or not path.is_file():
            return None
        if file_format in DIRECT_PREVIEW_FORMATS:
            return path, _image_media_type(file_format)
        if file_format in RAW_PREVIEW_FORMATS:
            return cached_raw_preview_file(self.settings, str(row["plan_id"]), str(row["item_id"]), path)
        return None

    def plan_group(self, plan_id: str, category: str, *, offset: int = 0, limit: int = PLAN_GROUP_SAMPLE_LIMIT) -> ImportPreflightGroupDto:
        if category not in CATEGORY_LABELS:
            raise ValueError("unsupported import preflight category")
        with self._lock:
            conn = self.require_conn()
            plan = conn.execute("SELECT plan_id FROM import_preflight_plans WHERE plan_id=?", (plan_id,)).fetchone()
            if not plan:
                raise ValueError("import preflight plan not found")
            return plan_group_response(conn, plan_id, category, offset=max(0, offset), limit=max(1, min(limit, 240)))

    def cleanup_preview_cache(self) -> None:
        cleanup_preview_cache_dir(self.settings)

    def _cleanup_plan_preview_cache(self, plan_id: str) -> None:
        cleanup_plan_preview_cache(self.settings, plan_id)


def _normalize_media_types(media_types: list[str] | None) -> list[str]:
    allowed = {"image", "video"}
    normalized = sorted({str(item).strip().lower() for item in media_types or [] if str(item).strip().lower() in allowed})
    return normalized or ["image", "video"]


def _normalize_strategy(strategy: str) -> str:
    normalized = (strategy or "fast").strip().lower()
    if normalized not in {"fast", "xxhash64"}:
        raise ValueError("unsupported import preflight dedupe strategy")
    return normalized


def _expires_at(now: float | None = None) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime((now or time.time()) + 30 * 60))


def _is_expired(expires_at: str) -> bool:
    try:
        return time.time() > calendar.timegm(time.strptime(expires_at, "%Y-%m-%d %H:%M:%S"))
    except ValueError:
        return True


def _stable_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def _target_root(conn: sqlite3.Connection, selected_path: Path) -> dict[str, Any]:
    selected_resolved = selected_path.resolve()
    rows = conn.execute(
        """
        SELECT root_id, root_path, display_name, status
        FROM library_roots
        WHERE status IN ('active', 'offline')
        """
    ).fetchall()
    candidates: list[dict[str, Any]] = []
    for row in rows:
        root_path = Path(row["root_path"]).resolve()
        try:
            selected_resolved.relative_to(root_path)
        except ValueError:
            continue
        candidates.append(dict(row))
    if not candidates:
        return {"root_id": None, "root_path": None, "selected_folder_path": ""}
    candidates.sort(key=lambda item: len(str(Path(item["root_path"]).resolve())), reverse=True)
    target = candidates[0]
    selected_folder_path = relative_to_root(Path(target["root_path"]), selected_resolved)
    if selected_folder_path == ".":
        selected_folder_path = ""
    return {**target, "selected_folder_path": selected_folder_path}


def _load_existing_assets(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in conn.execute(
            """
            SELECT a.asset_id, a.root_id, a.relative_path, a.absolute_path_hash,
                   a.size_bytes, a.mtime_ns, a.media_type, a.file_format,
                   a.content_signature, a.file_status,
                   r.root_path, r.display_name AS root_name
            FROM assets a
            JOIN library_roots r ON r.root_id=a.root_id
            WHERE r.status IN ('active', 'offline', 'removed')
            """
        ).fetchall()
    ]


def _totals(items: list[dict[str, Any]]) -> dict[str, int]:
    totals: dict[str, int] = {"total_items": len(items), "total_bytes": sum(int(item.get("size_bytes") or 0) for item in items)}
    for category in CATEGORY_LABELS:
        category_items = [item for item in items if item["category"] == category]
        totals[f"{category}_items"] = len(category_items)
        totals[f"{category}_bytes"] = sum(int(item.get("size_bytes") or 0) for item in category_items)
    return totals


def _insert_items(conn: sqlite3.Connection, plan_id: str, items: list[dict[str, Any]]) -> None:
    conn.executemany(
        """
        INSERT INTO import_preflight_items(
          item_id, plan_id, category, source_relative_path, target_relative_path,
          absolute_path, file_name, size_bytes, mtime_ns, media_type, file_format,
          content_signature, reason, match_asset_id, match_root_id, match_root_name,
          match_relative_path
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                new_id(),
                plan_id,
                item["category"],
                item["source_relative_path"],
                item["target_relative_path"],
                item["absolute_path"],
                item["file_name"],
                int(item.get("size_bytes") or 0),
                int(item.get("mtime_ns") or 0),
                item.get("media_type"),
                item.get("file_format"),
                item.get("content_signature"),
                item.get("reason"),
                item.get("match_asset_id"),
                item.get("match_root_id"),
                item.get("match_root_name"),
                item.get("match_relative_path"),
            )
            for item in items
        ],
    )


def _image_media_type(file_format: str) -> str:
    normalized = file_format.lower()
    if normalized == "jpg":
        normalized = "jpeg"
    return f"image/{normalized}"
