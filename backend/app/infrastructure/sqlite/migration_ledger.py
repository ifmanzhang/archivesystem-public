from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
import hashlib
import json
from typing import Any

from .transactions import transaction


LEDGER_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_migrations (
  version INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  checksum TEXT,
  diagnostic_json TEXT,
  applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""


@dataclass(frozen=True)
class NumberedMigration:
    version: int
    name: str
    apply: Callable[[Any], dict[str, Any] | None]

    @property
    def checksum(self) -> str:
        source = self._checksum_source(self._canonical_module)
        return hashlib.sha256(source.encode("utf-8")).hexdigest()

    @property
    def compatible_checksums(self) -> frozenset[str]:
        modules = {self._canonical_module, self.apply.__module__}
        if self._canonical_module.startswith("app."):
            modules.add(f"backend.{self._canonical_module}")
        return frozenset(
            hashlib.sha256(self._checksum_source(module).encode("utf-8")).hexdigest()
            for module in modules
        )

    @property
    def _canonical_module(self) -> str:
        module = self.apply.__module__
        return module.removeprefix("backend.") if module.startswith("backend.app.") else module

    def _checksum_source(self, module: str) -> str:
        return f"{self.version}:{self.name}:{module}.{self.apply.__name__}"


@dataclass(frozen=True)
class RetiredMigration:
    """A historical ledger identity that must be validated but never replayed."""

    version: int
    name: str
    callable_identity: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self._checksum_source(self._canonical_identity).encode("utf-8")).hexdigest()

    @property
    def compatible_checksums(self) -> frozenset[str]:
        identities = {self._canonical_identity, self.callable_identity}
        if self._canonical_identity.startswith("app."):
            identities.add(f"backend.{self._canonical_identity}")
        return frozenset(
            hashlib.sha256(self._checksum_source(identity).encode("utf-8")).hexdigest()
            for identity in identities
        )

    @property
    def _canonical_identity(self) -> str:
        identity = self.callable_identity
        return identity.removeprefix("backend.") if identity.startswith("backend.app.") else identity

    def _checksum_source(self, identity: str) -> str:
        return f"{self.version}:{self.name}:{identity}"


def ensure_migration_ledger(conn) -> None:
    conn.execute(LEDGER_SCHEMA)
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(schema_migrations)").fetchall()}
    if "checksum" not in columns:
        conn.execute("ALTER TABLE schema_migrations ADD COLUMN checksum TEXT")
    if "diagnostic_json" not in columns:
        conn.execute("ALTER TABLE schema_migrations ADD COLUMN diagnostic_json TEXT")


def migration_applied(conn, version: int) -> bool:
    ensure_migration_ledger(conn)
    row = conn.execute(
        "SELECT version FROM schema_migrations WHERE version=?",
        (version,),
    ).fetchone()
    return row is not None


def _migration_row(conn, version: int):
    ensure_migration_ledger(conn)
    return conn.execute(
        "SELECT version, name, checksum FROM schema_migrations WHERE version=?",
        (version,),
    ).fetchone()


def _validate_applied_migration(conn, migration: NumberedMigration, row) -> None:
    if row["name"] != migration.name:
        raise RuntimeError(
            f"schema migration {migration.version} name mismatch: "
            f"database={row['name']!r}, code={migration.name!r}"
        )
    stored_checksum = row["checksum"]
    if stored_checksum is None:
        # Ledgers created before checksums became mandatory are upgraded in
        # place after the stable migration name has been verified.
        conn.execute(
            "UPDATE schema_migrations SET checksum=? WHERE version=?",
            (migration.checksum, migration.version),
        )
        return
    if stored_checksum not in migration.compatible_checksums:
        raise RuntimeError(
            f"schema migration {migration.version} checksum mismatch: "
            f"database={stored_checksum!r}, code={migration.checksum!r}"
        )
    if stored_checksum != migration.checksum:
        conn.execute(
            "UPDATE schema_migrations SET checksum=? WHERE version=?",
            (migration.checksum, migration.version),
        )


def record_migration(
    conn,
    migration: NumberedMigration,
    *,
    diagnostic: dict[str, Any] | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO schema_migrations(version, name, checksum, diagnostic_json)
        VALUES (?, ?, ?, ?)
        """,
        (
            migration.version,
            migration.name,
            migration.checksum,
            json.dumps(diagnostic or {}, sort_keys=True),
        ),
    )


def run_numbered_migrations(conn, migrations: Iterable[NumberedMigration]) -> None:
    ordered = sorted(migrations, key=lambda item: item.version)
    if not ordered:
        with transaction(conn, mode="IMMEDIATE"):
            ensure_migration_ledger(conn)
        return
    for migration in ordered:
        # init_schema owns an outer IMMEDIATE transaction. The nested scope is
        # a savepoint there, and remains a complete IMMEDIATE transaction when
        # the runner is used independently. Re-reading the ledger while the
        # write slot is held prevents concurrent connections from applying the
        # same version twice.
        with transaction(conn, mode="IMMEDIATE"):
            ensure_migration_ledger(conn)
            row = _migration_row(conn, migration.version)
            if row is not None:
                _validate_applied_migration(conn, migration, row)
                continue
            diagnostic = migration.apply(conn) or {}
            record_migration(conn, migration, diagnostic=diagnostic)


def validate_retired_migrations(conn, migrations: Iterable[RetiredMigration]) -> None:
    """Validate known historical rows without inserting them into new ledgers."""
    ordered = sorted(migrations, key=lambda item: item.version)
    with transaction(conn, mode="IMMEDIATE"):
        ensure_migration_ledger(conn)
        for migration in ordered:
            row = _migration_row(conn, migration.version)
            if row is not None:
                _validate_applied_migration(conn, migration, row)


__all__ = [
    "NumberedMigration",
    "RetiredMigration",
    "ensure_migration_ledger",
    "migration_applied",
    "record_migration",
    "run_numbered_migrations",
    "validate_retired_migrations",
]
