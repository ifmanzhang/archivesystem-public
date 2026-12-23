from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from backend.app.core.system_utils import delete_sidecar_file, file_hash, is_database_locked, is_transient_sqlite_error, relative_to_anchor


class SystemUtilsTest(unittest.TestCase):
    def test_relative_to_anchor_returns_posix_relative_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            nested = base / "A" / "B" / "file.txt"
            nested.parent.mkdir(parents=True)
            nested.write_text("x", encoding="utf-8")

            self.assertEqual("A/B/file.txt", relative_to_anchor(base, nested))

    def test_file_hash_uses_selected_algorithm(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.bin"
            path.write_bytes(b"archivesystem")

            self.assertEqual("0bd87862a80beecd", file_hash(path, "xxhash64"))
            self.assertEqual("91ff79a671772fbfe5ee0af016e41c5a", file_hash(path, "md5"))

    def test_delete_sidecar_file_stays_inside_base(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "sidecar"
            target = base / "nested" / "thumb.jpg"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"x")

            delete_sidecar_file(base, "nested/thumb.jpg")

            self.assertFalse(target.exists())
            self.assertTrue(base.exists())

    def test_database_lock_detection(self) -> None:
        self.assertTrue(is_database_locked(sqlite3.OperationalError("database is locked")))
        self.assertTrue(is_database_locked(sqlite3.OperationalError("database table is locked")))
        self.assertFalse(is_database_locked(sqlite3.OperationalError("no such table")))

    def test_transient_sqlite_detection_includes_shared_cursor_errors(self) -> None:
        self.assertTrue(is_transient_sqlite_error(sqlite3.OperationalError("another row available")))
        self.assertTrue(is_transient_sqlite_error(sqlite3.OperationalError("no more rows available")))
        self.assertTrue(is_transient_sqlite_error(sqlite3.OperationalError("database is locked")))
        self.assertFalse(is_transient_sqlite_error(sqlite3.OperationalError("no such table")))


if __name__ == "__main__":
    unittest.main()
