from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from itertools import count
import sqlite3


_SAVEPOINT_IDS = count(1)
_TRANSACTION_MODES = {"DEFERRED", "IMMEDIATE", "EXCLUSIVE"}


@contextmanager
def transaction(
    conn: sqlite3.Connection,
    *,
    mode: str = "DEFERRED",
) -> Iterator[sqlite3.Connection]:
    """Own one atomic SQLite write boundary.

    A top-level scope starts and commits a transaction. If a transaction is
    already active, the scope uses a savepoint so nested services never commit
    or roll back their caller's work. Callers must serialize access to a given
    connection; ``in_transaction`` cannot distinguish nested calls from two
    threads interleaving work on the same connection.
    """
    normalized_mode = mode.upper()
    if normalized_mode not in _TRANSACTION_MODES:
        raise ValueError(f"unsupported SQLite transaction mode: {mode}")

    savepoint: str | None = None
    if conn.in_transaction:
        savepoint = f"archive_tx_{next(_SAVEPOINT_IDS)}"
        conn.execute(f"SAVEPOINT {savepoint}")
    else:
        conn.execute(f"BEGIN {normalized_mode}")

    try:
        yield conn
        if savepoint is None:
            conn.commit()
        else:
            conn.execute(f"RELEASE SAVEPOINT {savepoint}")
    except BaseException as primary_error:
        rollback_error = _rollback_transaction_scope(conn, savepoint)
        if rollback_error is not None:
            primary_error.add_note(f"SQLite rollback also failed: {rollback_error!r}")
            raise primary_error from rollback_error
        raise


@contextmanager
def owned_read_connection(
    connect: Callable[[], sqlite3.Connection],
) -> Iterator[sqlite3.Connection]:
    """Create and always close a caller-owned read connection."""
    conn = connect()
    try:
        yield conn
    except BaseException as primary_error:
        try:
            conn.close()
        except Exception as close_error:
            primary_error.add_note(f"SQLite connection close also failed: {close_error!r}")
            raise primary_error from close_error
        raise
    else:
        conn.close()


def _rollback_transaction_scope(
    conn: sqlite3.Connection,
    savepoint: str | None,
) -> Exception | None:
    if savepoint is None:
        try:
            conn.rollback()
        except Exception as exc:
            return exc
        return None

    errors: list[Exception] = []
    try:
        conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
    except Exception as exc:
        errors.append(exc)
    try:
        conn.execute(f"RELEASE SAVEPOINT {savepoint}")
    except Exception as exc:
        errors.append(exc)
    if not errors:
        return None
    if len(errors) == 1:
        return errors[0]
    return ExceptionGroup("SQLite savepoint rollback failed", errors)
