from __future__ import annotations

from pathlib import Path
import sqlite3
from typing import Any, Iterable

from .migrations import create_migrated_indexes, migrate_schema
from .schema import SCHEMA


def connect_database(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0, check_same_thread=False)
    conn.row_factory = _dict_factory
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def init_schema(conn) -> None:
    # executescript preserves its historical behavior of ending any caller
    # transaction, then leaves this explicit IMMEDIATE transaction open. All
    # schema DDL, data migrations, indexes, and ledger rows therefore publish
    # atomically or roll back together.
    try:
        conn.executescript(f"BEGIN IMMEDIATE;\n{SCHEMA}")
        migrate_schema(conn)
        create_migrated_indexes(conn)
        conn.commit()
    except BaseException as primary_error:
        try:
            conn.rollback()
        except Exception as rollback_error:
            primary_error.add_note(f"Schema migration rollback also failed: {rollback_error!r}")
            raise primary_error from rollback_error
        raise


def rows_to_dicts(rows: Iterable[Any]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


def _dict_factory(cursor, row) -> dict[str, Any]:
    return {
        column[0]: row[index]
        for index, column in enumerate(cursor.description[: len(row)])
    }
