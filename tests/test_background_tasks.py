from __future__ import annotations

import threading
import unittest

from backend.app.app_host.background_tasks import (
    BackgroundTaskRegistry,
    BackgroundTaskRegistryClosedError,
)
from backend.app.core.background_work import schedule_background_work


class BackgroundTaskRegistryTests(unittest.TestCase):
    def test_completed_task_is_observable_during_close(self) -> None:
        registry = BackgroundTaskRegistry()
        completed = threading.Event()

        registry.run("complete", completed.set)
        report = registry.close(1)

        self.assertTrue(completed.is_set())
        self.assertTrue(report.idle)
        self.assertFalse(report.accepting)
        self.assertFalse(report.timed_out)
        self.assertEqual(1, report.completed_total)
        self.assertEqual("completed", registry.snapshots()[0].status)

    def test_task_exception_is_recorded_without_stranding_registry(self) -> None:
        registry = BackgroundTaskRegistry()

        def fail() -> None:
            raise RuntimeError("worker failed")

        with self.assertLogs("backend.app.app_host.background_tasks", level="ERROR"):
            registry.run("failure", fail)
            report = registry.close(1)

        self.assertTrue(report.idle)
        self.assertEqual(1, report.failed_total)
        snapshot = registry.snapshots()[0]
        self.assertEqual("failed", snapshot.status)
        self.assertEqual("RuntimeError: worker failed", snapshot.error)

    def test_close_reports_timeout_then_observes_late_completion(self) -> None:
        registry = BackgroundTaskRegistry()
        started = threading.Event()
        release = threading.Event()

        def block() -> None:
            started.set()
            release.wait()

        registry.run("blocking", block)
        self.assertTrue(started.wait(timeout=1))

        timed_out = registry.close(0.01)

        self.assertTrue(timed_out.timed_out)
        self.assertEqual(1, len(timed_out.active_tasks))
        self.assertFalse(registry.accepting)
        release.set()
        completed = registry.close(1)
        self.assertFalse(completed.timed_out)
        self.assertTrue(completed.idle)
        self.assertEqual(1, completed.completed_total)

    def test_close_rejects_new_tasks(self) -> None:
        registry = BackgroundTaskRegistry()
        registry.close(0)

        with self.assertRaises(BackgroundTaskRegistryClosedError):
            registry.run("too-late", lambda: None)

    def test_close_waits_for_work_tracked_by_the_calling_thread(self) -> None:
        registry = BackgroundTaskRegistry()
        entered = threading.Event()
        release = threading.Event()

        def run_tracked_work() -> None:
            with registry.track("request"):
                entered.set()
                release.wait()

        worker = threading.Thread(target=run_tracked_work)
        worker.start()
        self.assertTrue(entered.wait(timeout=1))

        timed_out = registry.close(0.01)
        self.assertTrue(timed_out.timed_out)
        self.assertEqual("request", timed_out.active_tasks[0].name)

        release.set()
        worker.join(timeout=1)
        self.assertFalse(worker.is_alive())
        self.assertTrue(registry.close(1).idle)

    def test_admitted_request_can_schedule_work_while_new_requests_are_draining(self) -> None:
        registry = BackgroundTaskRegistry()
        admitted = threading.Event()
        schedule = threading.Event()
        child_completed = threading.Event()

        def request_work() -> None:
            with registry.track("request"):
                admitted.set()
                schedule.wait()
                registry.run("request-child", child_completed.set)

        request = threading.Thread(target=request_work)
        request.start()
        self.assertTrue(admitted.wait(timeout=1))

        registry.stop_accepting_requests()
        with self.assertRaises(BackgroundTaskRegistryClosedError):
            with registry.track("late-request"):
                pass

        schedule.set()
        request.join(timeout=1)
        self.assertFalse(request.is_alive())
        self.assertFalse(registry.wait_for_requests(1).timed_out)

        registry.stop_accepting()
        report = registry.close(1)
        self.assertTrue(child_completed.is_set())
        self.assertFalse(report.timed_out)

    def test_scheduler_failure_runs_compensation_but_worker_failure_does_not_duplicate_it(self) -> None:
        compensated: list[str] = []

        def reject(_name: str, _func) -> None:
            raise RuntimeError("thread start failed")

        with self.assertRaisesRegex(RuntimeError, "thread start failed"):
            schedule_background_work(
                reject,
                "rejected",
                lambda: None,
                on_schedule_error=lambda exc: compensated.append(str(exc)),
            )
        self.assertEqual(["thread start failed"], compensated)

        def run_inline(_name: str, func) -> None:
            func()

        with self.assertRaisesRegex(ValueError, "worker failed"):
            schedule_background_work(
                run_inline,
                "started",
                lambda: (_ for _ in ()).throw(ValueError("worker failed")),
                on_schedule_error=lambda exc: compensated.append(str(exc)),
            )
        self.assertEqual(["thread start failed"], compensated)


if __name__ == "__main__":
    unittest.main()
