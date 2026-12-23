from __future__ import annotations

from pathlib import Path
import re
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]
PYTHON_SQLITE_CONNECTION = REPO_ROOT / "backend" / "app" / "infrastructure" / "sqlite" / "database.py"
RUST_PRODUCTION_DB_READERS = [
    REPO_ROOT / "src-tauri" / "src" / "commands.rs",
    REPO_ROOT / "src-tauri" / "src" / "native_player" / "asset_resolver.rs",
]

WRITE_SQL_LITERAL_PATTERN = re.compile(
    r'(?:r#?"|")\s*(INSERT|UPDATE|DELETE|CREATE|DROP|ALTER|REPLACE|VACUUM)\b',
    re.IGNORECASE,
)


class DatabaseConnectionBoundaryContractTest(unittest.TestCase):
    def test_python_connection_remains_database_write_boundary(self) -> None:
        text = PYTHON_SQLITE_CONNECTION.read_text(encoding="utf-8")

        for marker in [
            "def connect_database",
            "PRAGMA foreign_keys = ON",
            "PRAGMA busy_timeout = 30000",
            "PRAGMA journal_mode = WAL",
            "PRAGMA synchronous = NORMAL",
            "def init_schema",
            "migrate_schema(conn)",
            "create_migrated_indexes(conn)",
        ]:
            self.assertIn(marker, text)

    def test_rust_production_sqlite_access_stays_read_only(self) -> None:
        for path in RUST_PRODUCTION_DB_READERS:
            text = path.read_text(encoding="utf-8")

            self.assertIn("Connection::open", text, path)
            self.assertIn("query_row", text, path)
            self.assertNotIn(".execute(", text, path)
            self.assertNotIn("execute_batch", text, path)
            match = WRITE_SQL_LITERAL_PATTERN.search(text)
            if match:
                self.fail(f"{path} contains write SQL marker {match.group(1)!r}")


if __name__ == "__main__":
    unittest.main()
