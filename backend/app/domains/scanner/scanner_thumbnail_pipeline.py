from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError, as_completed
import time
from typing import Callable, Iterator

from backend.app.domains.scanner.scanner_models import ThumbnailResult, ThumbnailTask


def build_thumbnail_results(
    tasks: list[ThumbnailTask],
    *,
    workers: int,
    item_timeout_seconds: float | None = None,
    raw_full_decode_fallback: bool,
    thumbnail_bytes_with_method: Callable[..., tuple[bytes | None, str | None]],
    on_wait: Callable[[], None] | None = None,
) -> Iterator[ThumbnailResult]:
    if not tasks:
        return
    worker_count = max(1, min(workers, len(tasks)))
    item_timeout = _normalise_timeout(item_timeout_seconds)
    if item_timeout is not None:
        yield from _build_thumbnail_results_with_timeout(
            tasks,
            workers=worker_count,
            item_timeout_seconds=item_timeout,
            raw_full_decode_fallback=raw_full_decode_fallback,
            thumbnail_bytes_with_method=thumbnail_bytes_with_method,
            on_wait=on_wait,
        )
        return
    if worker_count == 1:
        for task in tasks:
            yield build_thumbnail_result(
                task,
                raw_full_decode_fallback=raw_full_decode_fallback,
                thumbnail_bytes_with_method=thumbnail_bytes_with_method,
            )
        return

    with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="archive-thumb") as executor:
        task_iter = iter(tasks)
        pending = {}

        def submit_until_full() -> None:
            while len(pending) < worker_count:
                try:
                    task = next(task_iter)
                except StopIteration:
                    return
                future = executor.submit(
                    build_thumbnail_result,
                    task,
                    raw_full_decode_fallback=raw_full_decode_fallback,
                    thumbnail_bytes_with_method=thumbnail_bytes_with_method,
                )
                pending[future] = task

        submit_until_full()
        while pending:
            completed = next(as_completed(pending))
            pending.pop(completed, None)
            yield completed.result()
            submit_until_full()


def _build_thumbnail_results_with_timeout(
    tasks: list[ThumbnailTask],
    *,
    workers: int,
    item_timeout_seconds: float,
    raw_full_decode_fallback: bool,
    thumbnail_bytes_with_method: Callable[..., tuple[bytes | None, str | None]],
    on_wait: Callable[[], None] | None = None,
) -> Iterator[ThumbnailResult]:
    executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="archive-thumb")
    task_iter = iter(tasks)
    pending = {}
    started_at = {}

    def submit_until_full() -> None:
        while len(pending) < workers:
            try:
                task = next(task_iter)
            except StopIteration:
                return
            future = executor.submit(
                build_thumbnail_result,
                task,
                raw_full_decode_fallback=raw_full_decode_fallback,
                thumbnail_bytes_with_method=thumbnail_bytes_with_method,
            )
            pending[future] = task
            started_at[future] = time.monotonic()

    try:
        submit_until_full()
        while pending:
            try:
                completed = next(as_completed(list(pending), timeout=min(0.25, item_timeout_seconds)))
            except TimeoutError:
                if on_wait is not None:
                    on_wait()
                now = time.monotonic()
                expired = [
                    future
                    for future in list(pending)
                    if now - started_at.get(future, now) >= item_timeout_seconds
                ]
                for future in expired:
                    task = pending.pop(future)
                    started_at.pop(future, None)
                    future.cancel()
                    yield ThumbnailResult(
                        task=task,
                        thumbnail=None,
                        error=f"Thumbnail generation timed out after {item_timeout_seconds:.0f} seconds",
                    )
                submit_until_full()
                continue
            task = pending.pop(completed, None)
            started_at.pop(completed, None)
            if task is None:
                continue
            yield completed.result()
            submit_until_full()
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def _normalise_timeout(value: float | None) -> float | None:
    if value is None:
        return None
    try:
        timeout = float(value)
    except (TypeError, ValueError):
        return None
    return timeout if timeout > 0 else None


def build_thumbnail_result(
    task: ThumbnailTask,
    *,
    raw_full_decode_fallback: bool,
    thumbnail_bytes_with_method: Callable[..., tuple[bytes | None, str | None]],
) -> ThumbnailResult:
    try:
        if not task.file_path.exists() or not task.file_path.is_file():
            raise FileNotFoundError("Source file is missing")
        thumbnail, method = thumbnail_bytes_with_method(
            task.file_path,
            raw_full_decode_fallback=raw_full_decode_fallback,
        )
        if thumbnail is None:
            return ThumbnailResult(task=task, thumbnail=None, error="Cannot build thumbnail from this file")
        return ThumbnailResult(task=task, thumbnail=thumbnail, generation_method=method)
    except Exception as exc:
        return ThumbnailResult(task=task, thumbnail=None, error=str(exc))
