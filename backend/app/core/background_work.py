from __future__ import annotations

from collections.abc import Callable
import threading


RunBackground = Callable[[str, Callable[[], None]], None]


def schedule_background_work(
    run_background: RunBackground,
    name: str,
    func: Callable[[], None],
    *,
    on_schedule_error: Callable[[Exception], None],
) -> None:
    """Compensate durable state only when work could not be scheduled.

    A synchronous test runner may execute ``func`` and propagate its error. The
    started marker distinguishes that worker failure from a scheduler failure,
    because the worker itself owns its normal failed-state transition.
    """
    started = threading.Event()

    def tracked() -> None:
        started.set()
        func()

    try:
        run_background(name, tracked)
    except Exception as schedule_error:
        if not started.is_set():
            try:
                on_schedule_error(schedule_error)
            except Exception as compensation_error:
                schedule_error.add_note(f"Failed to compensate rejected background work: {compensation_error!r}")
                raise schedule_error from compensation_error
        raise


__all__ = ["RunBackground", "schedule_background_work"]
