from __future__ import annotations

from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from backend.app.infrastructure.sqlite.transactions import owned_read_connection, transaction


class SQLiteTransactionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.addCleanup(self.conn.close)
        self.conn.execute("CREATE TABLE values_for_test(value TEXT NOT NULL)")
        self.conn.commit()

    def values(self) -> list[str]:
        return [row[0] for row in self.conn.execute("SELECT value FROM values_for_test ORDER BY rowid")]

    def test_success_commits(self) -> None:
        with transaction(self.conn):
            self.conn.execute("INSERT INTO values_for_test(value) VALUES ('committed')")

        self.assertEqual(["committed"], self.values())
        self.assertFalse(self.conn.in_transaction)

    def test_body_failure_rolls_back(self) -> None:
        with self.assertRaisesRegex(ValueError, "write failed"):
            with transaction(self.conn):
                self.conn.execute("INSERT INTO values_for_test(value) VALUES ('rolled-back')")
                raise ValueError("write failed")

        self.assertEqual([], self.values())
        self.assertFalse(self.conn.in_transaction)

    def test_commit_failure_attempts_rollback_and_keeps_commit_error_primary(self) -> None:
        class CommitFailingConnection:
            in_transaction = False

            def __init__(self) -> None:
                self.rollback_calls = 0

            def execute(self, _sql: str):
                return self

            def commit(self) -> None:
                raise RuntimeError("commit failed")

            def rollback(self) -> None:
                self.rollback_calls += 1

        conn = CommitFailingConnection()
        with self.assertRaisesRegex(RuntimeError, "commit failed") as raised:
            with transaction(conn):  # type: ignore[arg-type]
                pass

        self.assertIsNone(raised.exception.__cause__)
        self.assertEqual(1, conn.rollback_calls)

    def test_commit_and_rollback_failure_keeps_commit_error_primary(self) -> None:
        class FailingConnection:
            in_transaction = False

            def execute(self, _sql: str):
                return self

            def commit(self) -> None:
                raise ValueError("commit failed")

            def rollback(self) -> None:
                raise RuntimeError("rollback failed")

        with self.assertRaisesRegex(ValueError, "commit failed") as raised:
            with transaction(FailingConnection()):  # type: ignore[arg-type]
                pass

        self.assertIsInstance(raised.exception.__cause__, RuntimeError)
        self.assertIn("rollback also failed", "\n".join(raised.exception.__notes__))

    def test_rollback_failure_preserves_the_original_exception(self) -> None:
        class RollbackFailingConnection:
            in_transaction = False

            def execute(self, _sql: str):
                return self

            def commit(self) -> None:
                pass

            def rollback(self) -> None:
                raise RuntimeError("rollback failed")

        conn = RollbackFailingConnection()
        with self.assertRaisesRegex(ValueError, "write failed") as raised:
            with transaction(conn):  # type: ignore[arg-type]
                raise ValueError("write failed")

        self.assertIsInstance(raised.exception.__cause__, RuntimeError)
        self.assertIn("rollback also failed", "\n".join(raised.exception.__notes__))

    def test_nested_failure_rolls_back_only_the_savepoint(self) -> None:
        with transaction(self.conn):
            self.conn.execute("INSERT INTO values_for_test(value) VALUES ('outer-before')")
            with self.assertRaisesRegex(ValueError, "nested failed"):
                with transaction(self.conn):
                    self.conn.execute("INSERT INTO values_for_test(value) VALUES ('nested')")
                    raise ValueError("nested failed")
            self.conn.execute("INSERT INTO values_for_test(value) VALUES ('outer-after')")

        self.assertEqual(["outer-before", "outer-after"], self.values())

    def test_nested_success_remains_owned_by_outer_transaction(self) -> None:
        with self.assertRaisesRegex(ValueError, "outer failed"):
            with transaction(self.conn):
                with transaction(self.conn):
                    self.conn.execute("INSERT INTO values_for_test(value) VALUES ('nested')")
                raise ValueError("outer failed")

        self.assertEqual([], self.values())

    def test_closed_connection_is_rejected_at_entry(self) -> None:
        conn = sqlite3.connect(":memory:")
        conn.close()

        with self.assertRaises(sqlite3.ProgrammingError):
            with transaction(conn):
                pass

    def test_immediate_mode_acquires_write_slot_before_read_snapshot(self) -> None:
        with TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "concurrency.db"
            first = sqlite3.connect(path)
            second = sqlite3.connect(path)
            try:
                first.execute("PRAGMA journal_mode=WAL")
                first.execute("PRAGMA busy_timeout=50")
                second.execute("PRAGMA busy_timeout=50")
                first.execute("CREATE TABLE concurrent_values(value TEXT NOT NULL)")
                first.commit()

                with transaction(first, mode="IMMEDIATE"):
                    first.execute("SELECT COUNT(*) FROM concurrent_values").fetchone()
                    with self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
                        with transaction(second, mode="IMMEDIATE"):
                            pass
                    self.assertFalse(second.in_transaction)

                with transaction(second, mode="IMMEDIATE"):
                    second.execute("INSERT INTO concurrent_values(value) VALUES ('after-release')")
                self.assertEqual(("after-release",), first.execute("SELECT value FROM concurrent_values").fetchone())
            finally:
                first.close()
                second.close()

    def test_owned_read_connection_closes_on_success_and_failure(self) -> None:
        opened: list[sqlite3.Connection] = []

        def connect() -> sqlite3.Connection:
            conn = sqlite3.connect(":memory:")
            opened.append(conn)
            return conn

        with owned_read_connection(connect) as conn:
            self.assertEqual((1,), conn.execute("SELECT 1").fetchone())
        with self.assertRaises(sqlite3.ProgrammingError):
            opened[0].execute("SELECT 1")

        with self.assertRaisesRegex(ValueError, "read failed"):
            with owned_read_connection(connect):
                raise ValueError("read failed")
        with self.assertRaises(sqlite3.ProgrammingError):
            opened[1].execute("SELECT 1")


if __name__ == "__main__":
    unittest.main()
