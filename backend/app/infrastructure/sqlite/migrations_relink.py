from __future__ import annotations


def create_relink_indexes(conn) -> None:
    conn.execute("CREATE INDEX IF NOT EXISTS idx_relink_candidates_root_status ON relink_candidates(root_id, status)")


__all__ = ["create_relink_indexes"]
