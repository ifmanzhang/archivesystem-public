from __future__ import annotations

import json
from pathlib import Path
import threading
from typing import Callable

from backend.app.core.background_work import schedule_background_work
from backend.app.core.config import Settings
from backend.app.core.errors import NotFoundError
from backend.app.core.ids import new_id, normalize_relative_path
from backend.app.core.security import resolve_directory
from backend.app.domains.copy_verify.copy_job_runtime import (
    COPY_JOB_KIND,
    COPY_STAGE,
    copy_terminal_status_from_items,
    public_copy_item_from_runtime,
    public_copy_job_from_runtime,
    runtime_item_from_copy_source,
    runtime_item_from_retry_source,
    runtime_update_from_copy_result,
    write_runtime_copy_report,
)
from backend.app.domains.copy_verify.copy_verify import (
    ALGORITHMS,
    EXPERIMENTAL_ALGORITHMS,
    copy_and_verify_file,
    enumerate_source_items,
    normalize_algorithm,
    remove_tmp_for_relative,
    root_label,
    validate_roots,
)
from backend.app.domains.jobs.failure_classifier import classify_failure
from backend.app.domains.jobs.runtime import JobRuntimeService
from backend.app.infrastructure.sqlite.transactions import transaction


class CopyJobService:
    def __init__(
        self,
        *,
        settings: Settings,
        lock: threading.RLock,
        require_conn: Callable,
        run_background: Callable[[str, Callable[[], None]], None] | None,
        active_workers: set[str],
    ) -> None:
        self.settings = settings
        self._lock = lock
        self._require_conn = require_conn
        self._run_background = run_background
        self._active_workers = active_workers

    def create_job(
        self,
        *,
        source_path: str | None = None,
        destination_path: str | None = None,
        source_paths: list[str] | None = None,
        destination_paths: list[str] | None = None,
        algorithm: str = "xxhash64",
        copy_concurrency: int = 1,
        verify_concurrency: int = 1,
    ) -> dict | list[dict]:
        source_roots = self._resolve_roots(source_paths, source_path, "source")
        destination_roots = self._resolve_roots(destination_paths, destination_path, "destination")
        normalized_algorithm = normalize_algorithm(algorithm)
        allowed_algorithms = set(ALGORITHMS)
        if self.settings.copy_verify_enable_blake3:
            allowed_algorithms |= EXPERIMENTAL_ALGORITHMS
        if normalized_algorithm not in allowed_algorithms:
            raise ValueError("Unsupported or disabled copy verification algorithm")
        copy_concurrency = min(max(int(copy_concurrency or 1), 1), 2)
        verify_concurrency = min(max(int(verify_concurrency or 1), 1), 4)

        jobs = [
            self._create_single_destination_job(
                source_roots=source_roots,
                destination_root=destination_root,
                algorithm=normalized_algorithm,
                copy_concurrency=copy_concurrency,
                verify_concurrency=verify_concurrency,
            )
            for destination_root in destination_roots
        ]
        return jobs[0] if len(jobs) == 1 else jobs

    def _resolve_roots(self, paths: list[str] | None, fallback: str | None, kind: str) -> list[Path]:
        raw_paths = paths if paths is not None else ([fallback] if fallback else [])
        roots: list[Path] = []
        seen: set[str] = set()
        for raw_path in raw_paths:
            if not raw_path or not raw_path.strip():
                continue
            root = resolve_directory(raw_path)
            key = str(root.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            roots.append(root)
        if not roots:
            raise ValueError(f"At least one {kind} directory is required")
        return roots

    def _create_single_destination_job(
        self,
        *,
        source_roots: list[Path],
        destination_root: Path,
        algorithm: str,
        copy_concurrency: int,
        verify_concurrency: int,
    ) -> dict:
        for source_root in source_roots:
            validate_roots(source_root, destination_root)

        files, skipped = self._enumerate_source_roots(source_roots)
        total_bytes = sum(int(item["size_bytes"]) for item in files)
        source_payloads = self._root_payloads(source_roots)
        destination_payloads = self._root_payloads([destination_root])
        source_root_label = source_payloads[0]["label"] if len(source_payloads) == 1 else f"{len(source_payloads)} source folders"
        scope = {
            "source_roots": source_payloads,
            "destination_roots": destination_payloads,
            "source_root_path": str(source_roots[0]),
            "source_root_label": source_root_label,
            "destination_root_path": str(destination_root),
            "destination_root_label": root_label(destination_root),
        }
        options = {
            "algorithm": algorithm,
            "copy_concurrency": copy_concurrency,
            "verify_concurrency": verify_concurrency,
            "total_bytes": total_bytes,
        }
        runtime_items = [runtime_item_from_copy_source(item) for item in [*files, *skipped]]
        job_id = new_id()
        report_path = self.settings.reports_dir / "copy_verify" / f"copy_verify_{job_id}.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            conn = self._require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                runtime = JobRuntimeService(conn)
                job = runtime.create_job(
                    job_id=job_id,
                    job_kind=COPY_JOB_KIND,
                    phase=COPY_STAGE,
                    scope=scope,
                    options=options,
                    total_items=len(runtime_items),
                    report_path=str(report_path),
                )
                if runtime_items:
                    runtime.add_items(job["job_id"], COPY_STAGE, runtime_items)
        self.start_worker(job["job_id"])
        return self.get_job(job["job_id"])

    def _enumerate_source_roots(self, source_roots: list[Path]) -> tuple[list[dict], list[dict]]:
        multi_source = len(source_roots) > 1
        labels = self._destination_prefixes(source_roots) if multi_source else [""]
        all_files: list[dict] = []
        all_skipped: list[dict] = []
        for source_root, prefix in zip(source_roots, labels, strict=True):
            files, skipped = enumerate_source_items(source_root)
            for item in [*files, *skipped]:
                source_relative_path = item["relative_path"]
                destination_relative_path = normalize_relative_path(f"{prefix}/{source_relative_path}") if prefix else source_relative_path
                enriched = {
                    **item,
                    "relative_path": destination_relative_path,
                    "source_root_path": str(source_root),
                    "source_root_label": root_label(source_root),
                    "source_relative_path": source_relative_path,
                }
                if item["status"] == "pending":
                    all_files.append(enriched)
                else:
                    all_skipped.append(enriched)
        return all_files, all_skipped

    def _destination_prefixes(self, source_roots: list[Path]) -> list[str]:
        used: set[str] = set()
        prefixes: list[str] = []
        for index, source_root in enumerate(source_roots, start=1):
            base = normalize_relative_path(root_label(source_root)).replace(":", "").strip() or f"source_{index}"
            candidate = base
            suffix = 2
            while candidate.lower() in used:
                candidate = f"{base}_{suffix}"
                suffix += 1
            used.add(candidate.lower())
            prefixes.append(candidate)
        return prefixes

    def _root_payloads(self, roots: list[Path]) -> list[dict[str, str]]:
        return [{"path": str(root), "label": root_label(root)} for root in roots]

    def list_jobs(self, limit: int = 50) -> list[dict]:
        with self._lock:
            conn = self._require_conn()
            runtime = JobRuntimeService(conn)
            jobs = runtime.list_jobs(limit=limit, job_kind=COPY_JOB_KIND)
            return [public_copy_job_from_runtime(job, runtime.list_items(job["job_id"])) for job in jobs]

    def get_job(self, job_id: str) -> dict:
        with self._lock:
            conn = self._require_conn()
            runtime = JobRuntimeService(conn)
            job = self._copy_job(runtime, job_id)
            items = runtime.list_items(job_id)
            payload = public_copy_job_from_runtime(job, items)
            payload["items"] = [public_copy_item_from_runtime(item) for item in items]
            return payload

    def pause_job(self, job_id: str) -> dict:
        with self._lock:
            conn = self._require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                runtime = JobRuntimeService(conn)
                self._copy_job(runtime, job_id)
                runtime.request_pause(job_id)
        return self.get_job(job_id)

    def cancel_job(self, job_id: str) -> dict:
        with self._lock:
            conn = self._require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                runtime = JobRuntimeService(conn)
                self._copy_job(runtime, job_id)
                runtime.request_cancel(job_id)
        self.start_worker(job_id)
        return self.get_job(job_id)

    def resume_job(self, job_id: str) -> dict:
        with self._lock:
            conn = self._require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                runtime = JobRuntimeService(conn)
                self._copy_job(runtime, job_id)
                runtime.request_resume(job_id)
        self.start_worker(job_id)
        return self.get_job(job_id)

    def retry_job(
        self,
        job_id: str,
        *,
        mode: str = "retry_all_retryable",
        item_ids: list[str] | None = None,
        policy: dict | None = None,
    ) -> dict:
        retry_job_id = new_id()
        report_path = self.settings.reports_dir / "copy_verify" / f"copy_verify_{retry_job_id}.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            conn = self._require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                runtime = JobRuntimeService(conn)
                source = self._copy_job(runtime, job_id)
                plan = runtime.plan_retry(job_id, mode=mode, item_ids=item_ids, policy=policy)
                plan_policy = _load_json_dict(plan.get("policy_json"))
                retryable_ids = set(plan_policy.get("retryable_item_ids") or [])
                retry_items = [item for item in runtime.list_items(job_id) if item["item_id"] in retryable_ids and int(item.get("retryable") or 0)]
                source_scope = _load_json_dict(source.get("scope_json"))
                source_options = _load_json_dict(source.get("options_json"))
                retry_job = runtime.create_job(
                    job_id=retry_job_id,
                    job_kind=COPY_JOB_KIND,
                    phase=COPY_STAGE,
                    scope=source_scope,
                    options=source_options,
                    total_items=len(retry_items),
                    retry_of_job_id=job_id,
                    attempt_index=int(source.get("attempt_index") or 1) + 1,
                    retry_policy=plan_policy,
                    report_path=str(report_path),
                )
                if retry_items:
                    runtime.add_items(
                        retry_job["job_id"],
                        COPY_STAGE,
                        [runtime_item_from_retry_source(item, attempt_index=int(retry_job["attempt_index"] or 1)) for item in retry_items],
                    )
                runtime.mark_retry_plan_executed(plan["retry_plan_id"], retry_job["job_id"])
        self.start_worker(retry_job["job_id"])
        return self.get_job(retry_job["job_id"])

    def start_worker(self, job_id: str) -> None:
        if self._run_background is None:
            raise RuntimeError("copy worker requires a configured background task runner")
        with self._lock:
            if job_id in self._active_workers:
                return
            self._active_workers.add(job_id)

        def run() -> None:
            try:
                self.run_job(job_id)
            finally:
                with self._lock:
                    self._active_workers.discard(job_id)

        try:
            schedule_background_work(
                self._run_background,
                f"copy-verify-{job_id}",
                run,
                on_schedule_error=lambda exc: self._mark_schedule_failed(job_id, exc),
            )
        except BaseException:
            with self._lock:
                self._active_workers.discard(job_id)
            raise

    def _mark_schedule_failed(self, job_id: str, error: Exception) -> None:
        with self._lock:
            conn = self._require_conn()
            with transaction(conn, mode="IMMEDIATE"):
                runtime = JobRuntimeService(conn)
                if runtime.job_exists(job_id):
                    runtime.fail_job(job_id, error, actor="copy-scheduler")

    def run_job(self, job_id: str) -> None:
        # The manual commits in this worker are intentional durable
        # checkpoints. They keep transactions short across file copy/hash I/O
        # and make pause/cancel/progress state visible between items.
        try:
            with self._lock:
                conn = self._require_conn()
                runtime = JobRuntimeService(conn)
                job = self._copy_job(runtime, job_id)
                if job["status"] == "queued":
                    runtime.start_job(job_id, phase=COPY_STAGE)
                elif job["status"] not in {"running", "pausing", "cancelling"}:
                    return
                conn.commit()

            while True:
                with self._lock:
                    conn = self._require_conn()
                    runtime = JobRuntimeService(conn)
                    job = self._copy_job(runtime, job_id)
                    if job["status"] == "pausing":
                        runtime.mark_paused(job_id)
                        conn.commit()
                        self._write_report(job_id)
                        return
                    if job["status"] == "cancelling":
                        self._cancel_pending_items(runtime, job)
                        runtime.finish_job(job_id, status="cancelled", phase="cancelled")
                        conn.commit()
                        self._write_report(job_id)
                        return
                    if job["status"] != "running":
                        return
                    item = self._pending_item(conn, job_id)
                    if not item:
                        items = runtime.list_items(job_id)
                        final_status = copy_terminal_status_from_items(items)
                        runtime.finish_job(job_id, status=final_status, phase=final_status)
                        conn.commit()
                        self._write_report(job_id)
                        return
                    runtime.update_item(
                        item["item_id"],
                        status="running",
                        diagnostic={"copy_status": "copying"},
                    )
                    conn.commit()

                source, destination_root, algorithm = self._copy_context(job, item)

                def progress(bytes_copied: int) -> None:
                    with self._lock:
                        progress_conn = self._require_conn()
                        progress_runtime = JobRuntimeService(progress_conn)
                        progress_runtime.update_item_progress(item["item_id"], bytes_processed=bytes_copied)
                        progress_runtime.heartbeat(
                            job_id,
                            phase=COPY_STAGE,
                            progress={"relative_path": item["relative_path"], "bytes_copied": bytes_copied},
                        )
                        progress_conn.commit()

                result = copy_and_verify_file(
                    source_root=source["source_root"],
                    destination_root=destination_root,
                    relative_path=item["relative_path"],
                    source_relative_path=source["source_relative_path"],
                    expected_size=source["expected_size"],
                    expected_mtime_ns=source["expected_mtime_ns"],
                    algorithm=algorithm,
                    progress_callback=progress,
                )
                result.setdefault("bytes_copied", int(item["bytes_processed"] or 0))

                with self._lock:
                    conn = self._require_conn()
                    runtime = JobRuntimeService(conn)
                    runtime.update_item(item["item_id"], **runtime_update_from_copy_result(result))
                    conn.commit()
        except Exception as exc:
            with self._lock:
                conn = self._require_conn()
                # A failed DB checkpoint can leave partial item writes in the
                # shared connection. Discard them before persisting failure.
                try:
                    conn.rollback()
                except Exception as rollback_error:
                    exc.add_note(f"Failed to discard partial copy job work: {rollback_error!r}")
                    raise exc from rollback_error
                with transaction(conn, mode="IMMEDIATE"):
                    runtime = JobRuntimeService(conn)
                    if runtime.job_exists(job_id):
                        runtime.fail_job(job_id, exc)
            try:
                self._write_report(job_id)
            except Exception:
                pass

    def _copy_job(self, runtime: JobRuntimeService, job_id: str) -> dict:
        job = runtime.get_job(job_id)
        if job["job_kind"] != COPY_JOB_KIND:
            raise NotFoundError("copy job not found")
        return job

    def _pending_item(self, conn, job_id: str):
        return conn.execute(
            """
            SELECT *
            FROM job_items
            WHERE job_id=? AND stage=? AND status='pending'
            ORDER BY relative_path ASC, created_at ASC
            LIMIT 1
            """,
            (job_id, COPY_STAGE),
        ).fetchone()

    def _copy_context(self, job: dict, item) -> tuple[dict, Path, str]:
        source = _load_json_dict(item["source_json"])
        scope = _load_json_dict(job["scope_json"])
        options = _load_json_dict(job["options_json"])
        destination_roots = scope.get("destination_roots") or []
        if not destination_roots:
            raise ValueError("copy job has no destination root")
        source_root_path = source.get("source_root_path")
        if not source_root_path:
            raise ValueError("copy item has no source root")
        return (
            {
                "source_root": Path(str(source_root_path)),
                "source_relative_path": str(source.get("source_relative_path") or item["relative_path"]),
                "expected_size": int(source.get("size_bytes") or item["bytes_total"] or 0),
                "expected_mtime_ns": int(source.get("mtime_ns") or 0),
            },
            Path(str(destination_roots[0]["path"])),
            str(options.get("algorithm") or "xxhash64"),
        )

    def _cancel_pending_items(self, runtime: JobRuntimeService, job: dict) -> None:
        scope = _load_json_dict(job["scope_json"])
        destination_roots = scope.get("destination_roots") or []
        destination_root = Path(str(destination_roots[0]["path"])) if destination_roots else None
        classification = classify_failure(status="cancelled")
        pending_items = runtime.list_items(job["job_id"], status="pending")
        # Remove temporary files before opening the item-update transaction.
        for item in pending_items:
            if destination_root is not None and item["relative_path"]:
                remove_tmp_for_relative(destination_root, item["relative_path"])
        for item in pending_items:
            runtime.update_item(
                item["item_id"],
                status="cancelled",
                error_code=classification.error_code,
                error_message="Cancelled before copy",
                failure_category=classification.failure_category,
                severity=classification.severity,
                retryable=classification.retryable,
                requires_user_action=classification.requires_user_action,
                diagnostic={"copy_status": "cancelled"},
            )

    def _write_report(self, job_id: str) -> None:
        with self._lock:
            conn = self._require_conn()
            runtime = JobRuntimeService(conn)
            job = self._copy_job(runtime, job_id)
            report_path = job.get("report_path")
            if not report_path:
                return
            write_runtime_copy_report(Path(report_path), job, runtime.list_items(job_id))


def _load_json_dict(value) -> dict:
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    try:
        loaded = json.loads(str(value))
    except (TypeError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}
