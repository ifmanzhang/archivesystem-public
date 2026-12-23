from __future__ import annotations

import sqlite3
import threading
from typing import Callable


class StartupMaintenanceService:
    def __init__(
        self,
        *,
        lock: threading.RLock,
        require_conn: Callable[[], sqlite3.Connection],
        run_background: Callable[[str, Callable[[], None]], None] | None = None,
    ):
        self._lock = lock
        self.require_conn = require_conn
        self._run_background = run_background
        self._started = False
        self._cancelled = threading.Event()

    def configure_background_runner(self, run_background: Callable[[str, Callable[[], None]], None]) -> None:
        if self._started:
            raise RuntimeError("startup maintenance has already been scheduled")
        self._run_background = run_background

    def schedule(self) -> None:
        if self._started:
            return
        if self._run_background is None:
            return
        self._started = True

        def run() -> None:
            if self._cancelled.wait(timeout=2):
                return
            with self._lock:
                self.run_once()

        self._run_background("startup-maintenance", run)

    def cancel(self) -> None:
        self._cancelled.set()

    def run_once(self) -> None:
        try:
            conn = self.require_conn()
        except Exception:
            return
        try:
            conn.execute("PRAGMA optimize")
            conn.commit()
        except Exception:
            # Startup should never fail just because opportunistic maintenance failed.
            conn.rollback()
