from __future__ import annotations

import os
import threading
import time
import traceback
from typing import Callable


def start_desktop_watchdog(settings) -> None:
    if os.environ.get("ARCHIVE_BACKEND_MANAGED_BY_DESKTOP") != "1":
        return
    try:
        desktop_pid = int(os.environ.get("ARCHIVE_DESKTOP_PID", "0") or "0")
    except ValueError:
        desktop_pid = 0
    heartbeat_file = os.environ.get("ARCHIVE_DESKTOP_HEARTBEAT_FILE")
    try:
        timeout_seconds = max(30, int(os.environ.get("ARCHIVE_DESKTOP_WATCHDOG_TIMEOUT_SECONDS", "120") or "120"))
    except ValueError:
        timeout_seconds = 120

    def watchdog_log(message: str) -> None:
        try:
            log_dir = settings.app_data / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            with (log_dir / "backend-watchdog.log").open("a", encoding="utf-8") as handle:
                handle.write(f"{int(time.time() * 1000)} {message}\n")
        except Exception:
            print(f"backend watchdog: {message}")

    def watchdog() -> None:
        while True:
            time.sleep(3)
            if desktop_pid and not _pid_exists(desktop_pid):
                watchdog_log(f"desktop pid missing; exiting backend desktop_pid={desktop_pid}")
                os._exit(0)
            if heartbeat_file:
                try:
                    heartbeat_age = time.time() - os.path.getmtime(heartbeat_file)
                except OSError:
                    heartbeat_age = timeout_seconds + 1
                if heartbeat_age > timeout_seconds and not desktop_pid:
                    watchdog_log(
                        f"desktop heartbeat stale without pid; exiting backend heartbeat_file={heartbeat_file} "
                        f"age={heartbeat_age:.1f}s timeout={timeout_seconds}s"
                    )
                    os._exit(0)
                if heartbeat_age > timeout_seconds:
                    watchdog_log(
                        f"desktop heartbeat stale but pid is alive; keeping backend running desktop_pid={desktop_pid} "
                        f"heartbeat_file={heartbeat_file} age={heartbeat_age:.1f}s timeout={timeout_seconds}s"
                    )

    threading.Thread(target=watchdog, name="archivesystem-desktop-watchdog", daemon=True).start()


def start_openclip_preload(
    settings,
    service,
    run_background: Callable[[str, Callable[[], None]], None],
) -> None:
    if settings.embedding_backend != "openclip" or not settings.openclip_preload_on_startup:
        return
    run_background("openclip-preload", service.preload_embedder)


def cleanup_preview_cache(service) -> bool:
    try:
        service.import_preflight_service().cleanup_preview_cache()
        return True
    except Exception:
        traceback.print_exc()
        return False


def shutdown_service(service) -> None:
    """Clean transient files before releasing database and model resources."""
    cleanup_preview_cache(service)
    try:
        service.shutdown()
    except Exception:
        # ArchiveService.shutdown() attempts every owned resource before raising.
        # Logging here keeps ASGI shutdown best-effort and non-blocking.
        traceback.print_exc()


def _pid_exists(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes

            process_query_limited_information = 0x1000
            handle = ctypes.windll.kernel32.OpenProcess(process_query_limited_information, False, pid)
            if handle:
                ctypes.windll.kernel32.CloseHandle(handle)
                return True
            return False
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False
