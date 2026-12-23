from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
import logging
import threading
import time
from typing import Literal


LOGGER = logging.getLogger(__name__)
TaskStatus = Literal["scheduled", "running", "completed", "failed"]
TaskKind = Literal["background", "request"]


class BackgroundTaskRegistryClosedError(RuntimeError):
    """Raised when work is submitted after application shutdown has begun."""


@dataclass(frozen=True)
class BackgroundTaskSnapshot:
    task_id: int
    kind: TaskKind
    name: str
    status: TaskStatus
    submitted_at: float
    started_at: float | None
    finished_at: float | None
    error: str | None


@dataclass(frozen=True)
class BackgroundTaskShutdownReport:
    accepting: bool
    active_tasks: tuple[BackgroundTaskSnapshot, ...]
    completed_total: int
    failed_total: int
    timed_out: bool

    @property
    def idle(self) -> bool:
        return not self.active_tasks


@dataclass
class _TaskRecord:
    task_id: int
    kind: TaskKind
    name: str
    status: TaskStatus
    submitted_at: float
    started_at: float | None = None
    finished_at: float | None = None
    error: str | None = None

    def snapshot(self) -> BackgroundTaskSnapshot:
        return BackgroundTaskSnapshot(
            task_id=self.task_id,
            kind=self.kind,
            name=self.name,
            status=self.status,
            submitted_at=self.submitted_at,
            started_at=self.started_at,
            finished_at=self.finished_at,
            error=self.error,
        )


class BackgroundTaskRegistry:
    """Own and drain asynchronous work using resources of one ASGI app."""

    def __init__(self, *, history_limit: int = 200) -> None:
        if history_limit < 1:
            raise ValueError("history_limit must be at least 1")
        self._condition = threading.Condition(threading.RLock())
        self._accepting = True
        self._accepting_requests = True
        self._next_task_id = 1
        self._active: dict[int, _TaskRecord] = {}
        self._history: deque[_TaskRecord] = deque(maxlen=history_limit)
        self._completed_total = 0
        self._failed_total = 0
        self._last_shutdown_report: BackgroundTaskShutdownReport | None = None

    @property
    def accepting(self) -> bool:
        with self._condition:
            return self._accepting

    @property
    def active_count(self) -> int:
        with self._condition:
            return len(self._active)

    @property
    def accepting_requests(self) -> bool:
        with self._condition:
            return self._accepting_requests

    @property
    def last_shutdown_report(self) -> BackgroundTaskShutdownReport | None:
        with self._condition:
            return self._last_shutdown_report

    def snapshots(self) -> tuple[BackgroundTaskSnapshot, ...]:
        with self._condition:
            records = [*self._history, *self._active.values()]
            return tuple(record.snapshot() for record in sorted(records, key=lambda item: item.task_id))

    def run(self, name: str, func: Callable[[], None]) -> None:
        """Start a named task or reject it once registry shutdown has begun."""
        record = self._register(name, kind="background", status="scheduled")

        thread = threading.Thread(
            target=self._execute,
            args=(record, func),
            name=f"archivesystem-{name}-{record.task_id}",
            daemon=True,
        )
        try:
            thread.start()
        except BaseException as exc:
            self._finish(record, exc)
            raise

    @contextmanager
    def track(self, name: str) -> Iterator[None]:
        """Register work already running in the caller, such as an ASGI request."""
        record = self._register(name, kind="request", status="running")
        try:
            yield
        except BaseException as exc:
            self._finish(record, exc)
            raise
        else:
            self._finish(record, None)

    def close(self, timeout_seconds: float | None) -> BackgroundTaskShutdownReport:
        """Stop accepting work and wait up to ``timeout_seconds`` for active tasks."""
        if timeout_seconds is not None and timeout_seconds < 0:
            raise ValueError("timeout_seconds must be non-negative or None")

        deadline = None if timeout_seconds is None else time.monotonic() + timeout_seconds
        with self._condition:
            self._accepting = False
            self._accepting_requests = False
            while self._active:
                if deadline is None:
                    self._condition.wait()
                    continue
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._condition.wait(timeout=remaining)

            report = self._build_report(timed_out=bool(self._active))
            self._last_shutdown_report = report
            return report

    def stop_accepting(self) -> None:
        """Reject future background submissions without waiting for current work."""
        with self._condition:
            self._accepting = False

    def stop_accepting_requests(self) -> None:
        """Reject new requests while allowing admitted requests to schedule work."""
        with self._condition:
            self._accepting_requests = False

    def wait_for_requests(self, timeout_seconds: float | None) -> BackgroundTaskShutdownReport:
        """Wait for requests admitted before draining began."""
        if timeout_seconds is not None and timeout_seconds < 0:
            raise ValueError("timeout_seconds must be non-negative or None")
        deadline = None if timeout_seconds is None else time.monotonic() + timeout_seconds
        with self._condition:
            while self._has_active_requests():
                if deadline is None:
                    self._condition.wait()
                    continue
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._condition.wait(timeout=remaining)
            report = self._build_report(timed_out=self._has_active_requests())
            self._last_shutdown_report = report
            return report

    def _execute(self, record: _TaskRecord, func: Callable[[], None]) -> None:
        with self._condition:
            record.status = "running"
            record.started_at = time.time()

        error: BaseException | None = None
        try:
            func()
        except BaseException as exc:
            error = exc
            LOGGER.exception("background task failed: %s", record.name)
        finally:
            self._finish(record, error)

    def _register(
        self,
        name: str,
        *,
        kind: TaskKind,
        status: Literal["scheduled", "running"],
    ) -> _TaskRecord:
        if not name.strip():
            raise ValueError("task name must not be empty")
        now = time.time()
        with self._condition:
            accepting = self._accepting if kind == "background" else self._accepting_requests
            if not accepting:
                raise BackgroundTaskRegistryClosedError("background task registry is closed")
            task_id = self._next_task_id
            self._next_task_id += 1
            record = _TaskRecord(
                task_id=task_id,
                kind=kind,
                name=name,
                status=status,
                submitted_at=now,
                started_at=now if status == "running" else None,
            )
            self._active[task_id] = record
            return record

    def _finish(self, record: _TaskRecord, error: BaseException | None) -> None:
        with self._condition:
            record.finished_at = time.time()
            if error is None:
                record.status = "completed"
                self._completed_total += 1
            else:
                record.status = "failed"
                record.error = _format_error(error)
                self._failed_total += 1
            self._active.pop(record.task_id, None)
            self._history.append(record)
            self._condition.notify_all()

    def _has_active_requests(self) -> bool:
        return any(record.kind == "request" for record in self._active.values())

    def _build_report(self, *, timed_out: bool) -> BackgroundTaskShutdownReport:
        active_tasks = tuple(record.snapshot() for record in sorted(self._active.values(), key=lambda item: item.task_id))
        return BackgroundTaskShutdownReport(
            accepting=self._accepting and self._accepting_requests,
            active_tasks=active_tasks,
            completed_total=self._completed_total,
            failed_total=self._failed_total,
            timed_out=timed_out,
        )


def _format_error(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"
