from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
from typing import Any

from backend.app.core.config import Settings
from backend.app.core.ids import new_id
from backend.app.core.sevenzip import (
    application_archive_key,
    resolve_7zip_status,
    sevenzip_archive_command,
    sevenzip_extract_stdout_command,
)
from backend.app.domains.jobs.plan_runtime import failed_item_from_error, finish_plan_runtime_job, start_plan_runtime_job
from backend.app.domains.storage.archive_package_constants import (
    ARCHIVE_PACKAGE_COMPRESSION,
    ARCHIVE_PACKAGE_MANIFEST_VERSION,
    ARCHIVE_PACKAGE_TTL_MINUTES,
)
from backend.app.domains.storage.archive_package_inventory import (
    active_job_counts,
    config_files,
    content_summary,
    exportable_artifacts,
    package_signature,
    package_warnings,
    vector_collections,
)
from backend.app.domains.storage.archive_package_manifest import (
    file_manifest_item,
    manifest as archive_package_manifest,
    restore_summary,
    write_json,
    write_package_report,
)
from backend.app.domains.storage.archive_package_staging import stage_archive_package
from backend.app.domains.storage.storage_readiness import export_readiness_report
from backend.app.infrastructure.sqlite.transactions import transaction


def create_archive_package_plan(*, settings: Settings, conn, vector_store: Any) -> dict[str, Any]:
    with transaction(conn):
        _expire_archive_package_plans(conn)
    repo_root = _repo_root()
    sevenzip = resolve_7zip_status(configured_path=settings.sevenzip_path, repo_root=repo_root)
    readiness = export_readiness_report(settings, conn, vector_store, qdrant_collection=settings.qdrant_collection)
    active_jobs = active_job_counts(conn)
    artifacts = exportable_artifacts(settings, conn)
    vectors = vector_collections(conn)
    configs = config_files(settings, repo_root)
    contents = content_summary(settings, artifacts=artifacts, vector_collections=vectors, config_files=configs)
    warnings = package_warnings(readiness)
    errors: list[str] = []
    if not sevenzip.get("available"):
        errors.append("7zip is not available")
    if readiness.get("status") == "error":
        errors.append("export readiness has blocking errors")
    if sum(active_jobs.values()):
        errors.append("active jobs or plans exist")
    plan_id = new_id()
    short_id = plan_id.split("-", 1)[0]
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    package_name = f"archive_package_{timestamp}_{short_id}.7z"
    package_path = settings.exports_dir / package_name
    staging_path = settings.temp_dir / "archive_exports" / plan_id
    encrypted = application_archive_key() is not None
    encryption_mode = "7z-header" if encrypted else "none"
    payload = {
        "manifest_version": ARCHIVE_PACKAGE_MANIFEST_VERSION,
        "compression": ARCHIVE_PACKAGE_COMPRESSION,
        "package_name": package_name,
        "package_path": str(package_path),
        "staging_path": str(staging_path),
        "encrypted": encrypted,
        "encryption_mode": encryption_mode,
        "sevenzip_path": sevenzip.get("path"),
        "contents": contents,
        "vector_collections": vectors,
        "config_files": configs,
        "signature": package_signature(settings, conn, artifacts=artifacts, vector_collections=vectors),
    }
    plan_hash = _stable_hash(payload)
    expires_at = _expires_at()
    status = "pending" if not errors else "blocked"
    with transaction(conn):
        conn.execute(
            """
            INSERT INTO archive_package_plans(
              plan_id, plan_hash, status, package_name, package_path, staging_path,
              encrypted, encryption_mode, totals_json, readiness_json, payload_json, expires_at, error_message
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                plan_id,
                plan_hash,
                status,
                package_name,
                str(package_path),
                str(staging_path),
                1 if encrypted else 0,
                encryption_mode,
                json.dumps(contents, ensure_ascii=False, sort_keys=True),
                json.dumps(
                    {"readiness": readiness, "sevenzip": sevenzip, "warnings": warnings, "errors": errors, "active_jobs": active_jobs},
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                json.dumps(payload, ensure_ascii=False, sort_keys=True),
                expires_at,
                "; ".join(errors) if errors else None,
            ),
        )
        return archive_package_plan_response(conn, plan_id)


def execute_archive_package_plan(*, settings: Settings, conn, vector_store: Any, plan_id: str, plan_hash: str) -> dict[str, Any]:
    plan = conn.execute("SELECT * FROM archive_package_plans WHERE plan_id=?", (plan_id,)).fetchone()
    if not plan:
        raise ValueError("archive package plan not found")
    if plan["plan_hash"] != plan_hash:
        raise ValueError("archive package plan hash mismatch")
    if plan["status"] != "pending":
        raise ValueError("archive package plan is not executable")
    if conn.execute("SELECT CURRENT_TIMESTAMP > ? AS expired", (plan["expires_at"],)).fetchone()["expired"]:
        with transaction(conn):
            conn.execute("UPDATE archive_package_plans SET status='expired', finished_at=CURRENT_TIMESTAMP WHERE plan_id=?", (plan_id,))
        raise ValueError("archive package plan expired")
    active_jobs = active_job_counts(conn)
    if sum(active_jobs.values()):
        raise ValueError("active jobs or plans exist; finish them before creating an archive package")

    payload = json.loads(plan["payload_json"])
    current_artifacts = exportable_artifacts(settings, conn)
    current_vector_collections = vector_collections(conn)
    current_signature = package_signature(
        settings,
        conn,
        artifacts=current_artifacts,
        vector_collections=current_vector_collections,
    )
    if current_signature != payload.get("signature"):
        raise ValueError("archive package plan changed; generate a new plan")

    sevenzip = resolve_7zip_status(configured_path=settings.sevenzip_path, repo_root=_repo_root())
    if not sevenzip.get("available"):
        raise ValueError("7zip is not available")

    staging = Path(payload["staging_path"]).resolve()
    package_path = Path(payload["package_path"]).resolve()
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    package_path.parent.mkdir(parents=True, exist_ok=True)
    if package_path.exists():
        package_path.unlink()

    with transaction(conn):
        conn.execute("UPDATE archive_package_plans SET status='executing', started_at=CURRENT_TIMESTAMP WHERE plan_id=?", (plan_id,))
        start_plan_runtime_job(
            conn,
            job_id=plan_id,
            job_kind="archive_package",
            phase="executing",
            scope={"plan_id": plan_id, "package_name": plan["package_name"], "package_path": plan["package_path"]},
            options={"compression": ARCHIVE_PACKAGE_COMPRESSION, "encrypted": bool(plan["encrypted"])},
            progress={"package_path": str(package_path), "staging_path": str(staging)},
        )

    try:
        write_json(staging / "readiness.json", json.loads(plan["readiness_json"]))
        package_payload = {
            **payload,
            "artifacts": current_artifacts,
            "vector_collections": current_vector_collections,
            "config_files": config_files(settings, _repo_root()),
        }
        files = stage_archive_package(settings, conn, vector_store, payload=package_payload, staging=staging)
        files.append(file_manifest_item(staging, staging / "readiness.json", category="report"))
        manifest = archive_package_manifest(settings, plan=plan, payload=package_payload, files=files)
        manifest_path = staging / "manifest.json"
        write_json(manifest_path, manifest)

        command = sevenzip_archive_command(
            executable=str(sevenzip["path"]),
            archive_path=package_path,
            encrypted=bool(payload.get("encrypted")),
            password=application_archive_key(),
        )
        completed = subprocess.run(
            command,
            cwd=str(staging),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            raise RuntimeError((completed.stderr or completed.stdout or "7zip archive creation failed").strip())
        report_path = write_package_report(settings, manifest=manifest, package_path=package_path, sevenzip_output=completed.stdout)
        with transaction(conn):
            conn.execute(
                """
                UPDATE archive_package_plans
                SET status='completed', finished_at=CURRENT_TIMESTAMP, package_path=?, report_path=?, error_message=NULL
                WHERE plan_id=?
                """,
                (str(package_path), str(report_path), plan_id),
            )
            finish_plan_runtime_job(
                conn,
                job_id=plan_id,
                status="completed",
                phase="completed",
                result_path=str(package_path),
                report_path=str(report_path),
            )
            return archive_package_plan_response(conn, plan_id)
    except Exception as exc:
        try:
            with transaction(conn):
                conn.execute(
                    "UPDATE archive_package_plans SET status='failed', finished_at=CURRENT_TIMESTAMP, error_message=? WHERE plan_id=?",
                    (str(exc), plan_id),
                )
                finish_plan_runtime_job(
                    conn,
                    job_id=plan_id,
                    status="failed",
                    phase="failed",
                    error_message=str(exc),
                    failed_items=[failed_item_from_error(kind="archive_package", item_id=plan_id, error=exc)],
                )
        except Exception as record_error:
            exc.add_note(f"Failed to persist archive package failure state: {record_error!r}")
            raise exc from record_error
        raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def archive_package_restore_preflight(*, settings: Settings, package_path: str) -> dict[str, Any]:
    package = Path(package_path).expanduser().resolve()
    sevenzip = resolve_7zip_status(configured_path=settings.sevenzip_path, repo_root=_repo_root())
    errors: list[str] = []
    warnings: list[str] = []
    manifest: dict[str, Any] | None = None
    if not package.exists():
        errors.append("archive package does not exist")
    if not sevenzip.get("available"):
        errors.append("7zip is not available")
    if not errors:
        command = sevenzip_extract_stdout_command(executable=str(sevenzip["path"]), archive_path=package, member="manifest.json")
        key = application_archive_key()
        if key:
            command.insert(2, f"-p{key}")
        try:
            completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=30, check=False)
            if completed.returncode != 0:
                raise RuntimeError((completed.stderr or completed.stdout or "manifest extraction failed").strip())
            manifest = json.loads(completed.stdout)
        except Exception as exc:
            errors.append(str(exc))
    if manifest:
        if int(manifest.get("manifest_version") or 0) != ARCHIVE_PACKAGE_MANIFEST_VERSION:
            warnings.append("archive package manifest version differs from this app")
        if manifest.get("encrypted") and not application_archive_key():
            errors.append("archive package is encrypted but no application key is available")
    status = "ok" if not errors and not warnings else ("error" if errors else "warning")
    return {
        "status": status,
        "package_path": str(package),
        "readable": manifest is not None and not errors,
        "encrypted": bool(manifest.get("encrypted")) if manifest else False,
        "encryption_mode": str(manifest.get("encryption_mode") or "unknown") if manifest else "unknown",
        "compatible": manifest is not None and not errors,
        "summary": restore_summary(manifest),
        "manifest": manifest,
        "errors": errors,
        "warnings": warnings,
        "sevenzip": sevenzip,
    }


def archive_package_plan_response(conn, plan_id: str) -> dict[str, Any]:
    plan = conn.execute("SELECT * FROM archive_package_plans WHERE plan_id=?", (plan_id,)).fetchone()
    if not plan:
        raise ValueError("archive package plan not found")
    readiness = json.loads(plan["readiness_json"])
    contents = json.loads(plan["totals_json"])
    return {
        "plan_id": plan["plan_id"],
        "plan_hash": plan["plan_hash"],
        "status": plan["status"],
        "package_name": plan["package_name"],
        "package_path": plan["package_path"],
        "report_path": plan["report_path"],
        "created_at": plan["created_at"],
        "expires_at": plan["expires_at"],
        "encrypted": bool(plan["encrypted"]),
        "encryption_mode": plan["encryption_mode"],
        "compression": ARCHIVE_PACKAGE_COMPRESSION,
        "estimated_bytes": sum(int(item.get("bytes") or 0) for item in contents),
        "contents": contents,
        "readiness": readiness.get("readiness", {}),
        "sevenzip": readiness.get("sevenzip", {}),
        "warnings": readiness.get("warnings", []),
        "errors": readiness.get("errors", []),
        "can_execute": plan["status"] == "pending",
        "error_message": plan["error_message"],
    }


def _expire_archive_package_plans(conn) -> int:
    return int(
        conn.execute(
            """
            UPDATE archive_package_plans
            SET status='expired', finished_at=CURRENT_TIMESTAMP
            WHERE status='pending' AND expires_at < CURRENT_TIMESTAMP
            """
        ).rowcount
        or 0
    )


def _expires_at() -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=ARCHIVE_PACKAGE_TTL_MINUTES)).strftime("%Y-%m-%d %H:%M:%S")


def _stable_hash(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


__all__ = [
    "archive_package_plan_response",
    "archive_package_restore_preflight",
    "create_archive_package_plan",
    "execute_archive_package_plan",
]
