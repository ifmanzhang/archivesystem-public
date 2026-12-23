from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.app.infrastructure.sqlite.database import rows_to_dicts
from backend.app.dtos.relink import MissingRelinkAsset, RelinkCandidateDto
from backend.app.core.ids import new_id
from backend.app.core.security import path_hash


def missing_assets_for_relink(conn, root_id: str, folder_path: str | None = None) -> list[MissingRelinkAsset]:
    clauses = ["root_id=?", "file_status IN ('missing', 'needs_verify')"]
    params: list[Any] = [root_id]
    normalized_folder = folder_path.replace("\\", "/").strip("/") if folder_path else ""
    if normalized_folder:
        clauses.append("relative_path LIKE ?")
        params.append(f"{normalized_folder}/%")
    return rows_to_dicts(
        conn.execute(
            f"""
            SELECT asset_id, relative_path, size_bytes, mtime_ns, file_format, content_signature
            FROM assets
            WHERE {' AND '.join(clauses)}
            ORDER BY relative_path ASC
            """,
            params,
        ).fetchall()
    )


def insert_relink_candidate(
    conn,
    *,
    root_id: str,
    asset_id: str,
    old_relative_path: str,
    new_relative_path: str,
    match_method: str,
    confidence: str,
    size_bytes: int,
    mtime_ns: int,
    hash_algorithm: str | None = None,
    hash_value: str | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO relink_candidates(
          candidate_id, root_id, asset_id, old_relative_path, new_relative_path,
          match_method, confidence, size_bytes, mtime_ns, hash_algorithm, hash_value
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(asset_id, new_relative_path, match_method) DO UPDATE SET
          confidence=excluded.confidence,
          size_bytes=excluded.size_bytes,
          mtime_ns=excluded.mtime_ns,
          hash_algorithm=excluded.hash_algorithm,
          hash_value=excluded.hash_value,
          status='pending',
          resolved_at=NULL
        """,
        (
            new_id(),
            root_id,
            asset_id,
            old_relative_path,
            new_relative_path,
            match_method,
            confidence,
            size_bytes,
            mtime_ns,
            hash_algorithm,
            hash_value,
        ),
    )


def list_relink_candidates(conn, root_id: str | None = None, status: str = "pending") -> list[RelinkCandidateDto]:
    clauses = ["c.status=?"]
    params: list[Any] = [status]
    if root_id:
        clauses.append("c.root_id=?")
        params.append(root_id)
    return rows_to_dicts(
        conn.execute(
            f"""
            SELECT c.*, a.file_format, a.size_bytes AS asset_size_bytes, r.display_name AS root_name
            FROM relink_candidates c
            JOIN assets a ON a.asset_id=c.asset_id
            JOIN library_roots r ON r.root_id=c.root_id
            WHERE {' AND '.join(clauses)}
            ORDER BY c.created_at DESC
            """,
            params,
        ).fetchall()
    )


def pending_relink_candidate(conn, candidate_id: str):
    return conn.execute("SELECT * FROM relink_candidates WHERE candidate_id=? AND status='pending'", (candidate_id,)).fetchone()


def relink_candidate(conn, candidate_id: str):
    return conn.execute("SELECT * FROM relink_candidates WHERE candidate_id=?", (candidate_id,)).fetchone()


def target_relative_path_conflict(conn, candidate) -> bool:
    return (
        conn.execute(
            """
            SELECT asset_id
            FROM assets
            WHERE root_id=? AND relative_path=? AND asset_id<>?
            """,
            (candidate["root_id"], candidate["new_relative_path"], candidate["asset_id"]),
        ).fetchone()
        is not None
    )


def mark_relink_candidate_conflict(conn, candidate_id: str) -> None:
    conn.execute("UPDATE relink_candidates SET status='conflict', resolved_at=CURRENT_TIMESTAMP WHERE candidate_id=?", (candidate_id,))


def root_path_for_candidate(conn, candidate) -> Path:
    root = conn.execute("SELECT root_path FROM library_roots WHERE root_id=?", (candidate["root_id"],)).fetchone()
    return Path(root["root_path"])


def apply_relink_candidate_to_asset(conn, candidate) -> None:
    root_path = root_path_for_candidate(conn, candidate)
    conn.execute(
        """
        UPDATE assets
        SET previous_relative_path=relative_path,
            relative_path=?,
            absolute_path_hash=?,
            size_bytes=?,
            mtime_ns=?,
            file_status='online',
            missing_since=NULL,
            last_seen_at=CURRENT_TIMESTAMP,
            updated_at=CURRENT_TIMESTAMP
        WHERE asset_id=?
        """,
        (
            candidate["new_relative_path"],
            path_hash(root_path / candidate["new_relative_path"]),
            candidate["size_bytes"],
            candidate["mtime_ns"],
            candidate["asset_id"],
        ),
    )


def mark_relink_candidate_accepted(conn, candidate) -> None:
    conn.execute(
        "UPDATE relink_candidates SET status='accepted', resolved_at=CURRENT_TIMESTAMP WHERE candidate_id=?",
        (candidate["candidate_id"],),
    )
    conn.execute(
        "UPDATE relink_candidates SET status='rejected', resolved_at=CURRENT_TIMESTAMP WHERE asset_id=? AND status='pending'",
        (candidate["asset_id"],),
    )


def mark_relink_candidate_rejected(conn, candidate_id: str) -> None:
    conn.execute("UPDATE relink_candidates SET status='rejected', resolved_at=CURRENT_TIMESTAMP WHERE candidate_id=?", (candidate_id,))

