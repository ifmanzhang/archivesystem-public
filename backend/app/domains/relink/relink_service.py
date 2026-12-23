from __future__ import annotations

from pathlib import Path

from backend.app.core.config import Settings
from backend.app.domains.copy_verify.copy_verify import ALGORITHMS, EXPERIMENTAL_ALGORITHMS, normalize_algorithm
from backend.app.maintenance.coverage import mark_coverage_snapshots_stale
from backend.app.dtos.relink import MissingRelinkAsset, RelinkCandidateDto, RelinkLocatedRootResult, RelinkScanResult, RelinkStatsDto
from backend.app.core.errors import NotFoundError
from backend.app.domains.relink.relink_candidate_matching import (
    candidate_confidence,
    filename_candidate_index,
    iter_relink_search_files,
    missing_asset_match_key,
    relink_root_anchor,
)
from backend.app.domains.relink.relink_repository import (
    apply_relink_candidate_to_asset,
    insert_relink_candidate,
    list_relink_candidates as repository_list_relink_candidates,
    mark_relink_candidate_accepted,
    mark_relink_candidate_conflict,
    mark_relink_candidate_rejected,
    missing_assets_for_relink,
    pending_relink_candidate,
    relink_candidate,
    target_relative_path_conflict,
)
from backend.app.core.security import ensure_app_derived, path_hash, resolve_directory
from backend.app.core.system_utils import file_hash, relative_to_anchor


def locate_root(
    *,
    settings: Settings,
    conn,
    root_id: str,
    new_path: str,
    auto_update_children: bool = True,
) -> RelinkLocatedRootResult:
    root = conn.execute("SELECT * FROM library_roots WHERE root_id=? AND status IN ('active', 'offline')", (root_id,)).fetchone()
    if not root:
        raise NotFoundError("root not found")
    new_root_path = resolve_directory(new_path)
    sidecar_path = ensure_app_derived(settings.app_data)
    stats: RelinkStatsDto = {"restored": 0, "missing": 0, "needs_verify": 0, "conflicts": 0, "total": 0}
    if auto_update_children:
        assets = conn.execute("SELECT asset_id, relative_path, size_bytes, file_format FROM assets WHERE root_id=?", (root_id,)).fetchall()
        for asset in assets:
            stats["total"] += 1
            candidate = new_root_path / asset["relative_path"]
            if not candidate.exists() or not candidate.is_file():
                conn.execute(
                    """
                    UPDATE assets
                    SET file_status='missing',
                        missing_since=COALESCE(missing_since, CURRENT_TIMESTAMP),
                        updated_at=CURRENT_TIMESTAMP
                    WHERE asset_id=?
                    """,
                    (asset["asset_id"],),
                )
                stats["missing"] += 1
                continue
            suffix = candidate.suffix.lower().lstrip(".") or "unknown"
            size = candidate.stat().st_size
            if size == asset["size_bytes"] and suffix == asset["file_format"]:
                conn.execute(
                    """
                    UPDATE assets
                    SET file_status='online',
                        missing_since=NULL,
                        last_seen_at=CURRENT_TIMESTAMP,
                        updated_at=CURRENT_TIMESTAMP
                    WHERE asset_id=?
                    """,
                    (asset["asset_id"],),
                )
                stats["restored"] += 1
            else:
                conn.execute(
                    """
                    UPDATE assets
                    SET file_status='needs_verify',
                        updated_at=CURRENT_TIMESTAMP
                    WHERE asset_id=?
                    """,
                    (asset["asset_id"],),
                )
                stats["needs_verify"] += 1
    conn.execute(
        """
        UPDATE library_roots
        SET previous_root_path=root_path,
            root_path=?,
            sidecar_path=?,
            display_name=?,
            status='active',
            last_seen_at=CURRENT_TIMESTAMP,
            offline_since=NULL
        WHERE root_id=?
        """,
        (str(new_root_path), str(sidecar_path), new_root_path.name or str(new_root_path), root_id),
    )
    mark_coverage_snapshots_stale(conn, root_id=root_id, reason="relink:locate_root")
    conn.commit()
    located = dict(conn.execute("SELECT * FROM library_roots WHERE root_id=?", (root_id,)).fetchone())
    located["relink_stats"] = stats
    return located


def create_filename_relink_candidates(
    *,
    conn,
    root_id: str,
    search_path: str,
    folder_path: str | None = None,
) -> RelinkScanResult:
    root = conn.execute("SELECT * FROM library_roots WHERE root_id=? AND status IN ('active', 'offline')", (root_id,)).fetchone()
    if not root:
        raise NotFoundError("root not found")
    search_root = resolve_directory(search_path)
    missing_assets = missing_assets_for_relink(conn, root_id, folder_path)
    candidates_by_key = filename_candidate_index(search_root)

    created = 0
    conflicts = 0
    root_path = relink_root_anchor(root["root_path"], search_root)
    for asset in missing_assets:
        matches = candidates_by_key.get(missing_asset_match_key(asset), [])
        if not matches:
            continue
        confidence = candidate_confidence(matches)
        if confidence == "conflict":
            conflicts += 1
        for match in matches:
            insert_relink_candidate(
                conn,
                root_id=root_id,
                asset_id=asset["asset_id"],
                old_relative_path=asset["relative_path"],
                new_relative_path=relative_to_anchor(root_path, match),
                match_method="filename",
                confidence=confidence,
                size_bytes=match.stat().st_size,
                mtime_ns=match.stat().st_mtime_ns,
            )
            created += 1
    conn.commit()
    return {"created_candidates": created, "conflicts": conflicts, "checked_assets": len(missing_assets)}


def create_hash_relink_candidates(
    *,
    settings: Settings,
    conn,
    root_id: str,
    search_path: str,
    algorithm: str = "xxhash64",
    folder_path: str | None = None,
) -> RelinkScanResult:
    normalized = normalize_algorithm(algorithm)
    allowed = set(ALGORITHMS)
    if settings.copy_verify_enable_blake3:
        allowed |= EXPERIMENTAL_ALGORITHMS
    if normalized not in allowed:
        raise ValueError("unsupported or disabled relink hash algorithm")

    root = conn.execute("SELECT * FROM library_roots WHERE root_id=? AND status IN ('active', 'offline')", (root_id,)).fetchone()
    if not root:
        raise NotFoundError("root not found")
    search_root = resolve_directory(search_path)
    missing_assets = missing_assets_for_relink(conn, root_id, folder_path)
    asset_hashes: dict[str, list[MissingRelinkAsset]] = {}
    root_path = relink_root_anchor(root["root_path"], search_root)
    for asset in missing_assets:
        stored_hash = conn.execute(
            "SELECT value FROM asset_metadata WHERE asset_id=? AND key=?",
            (asset["asset_id"], f"hash:{normalized}"),
        ).fetchone()
        if stored_hash:
            asset_hashes.setdefault(stored_hash["value"], []).append(asset)
            continue
        old_path = Path(root["root_path"]) / asset["relative_path"]
        if old_path.exists() and old_path.is_file():
            try:
                digest = file_hash(old_path, normalized)
            except OSError:
                continue
            conn.execute(
                """
                INSERT INTO asset_metadata(asset_id, key, value)
                VALUES (?, ?, ?)
                ON CONFLICT(asset_id, key) DO UPDATE SET value=excluded.value
                """,
                (asset["asset_id"], f"hash:{normalized}", digest),
            )
            asset_hashes.setdefault(digest, []).append(asset)
    if not asset_hashes:
        return {"created_candidates": 0, "conflicts": 0, "checked_files": 0, "checked_assets": len(missing_assets)}

    created = 0
    conflicts = 0
    checked_files = 0
    for path, stat in iter_relink_search_files(search_root):
        checked_files += 1
        try:
            digest = file_hash(path, normalized)
        except OSError:
            continue
        matches = asset_hashes.get(digest, [])
        if not matches:
            continue
        confidence = candidate_confidence(matches)
        if confidence == "conflict":
            conflicts += 1
        for asset in matches:
            insert_relink_candidate(
                conn,
                root_id=root_id,
                asset_id=asset["asset_id"],
                old_relative_path=asset["relative_path"],
                new_relative_path=relative_to_anchor(root_path, path),
                match_method=f"hash:{normalized}",
                confidence=confidence,
                size_bytes=stat.st_size,
                mtime_ns=stat.st_mtime_ns,
                hash_algorithm=normalized,
                hash_value=digest,
            )
            created += 1
    conn.commit()
    return {
        "created_candidates": created,
        "conflicts": conflicts,
        "checked_files": checked_files,
        "checked_assets": len(missing_assets),
    }


def list_relink_candidates(conn, root_id: str | None = None, status: str = "pending") -> list[RelinkCandidateDto]:
    return repository_list_relink_candidates(conn, root_id=root_id, status=status)


def accept_relink_candidate(conn, candidate_id: str) -> RelinkCandidateDto:
    candidate = pending_relink_candidate(conn, candidate_id)
    if not candidate:
        raise NotFoundError("relink candidate not found")
    if target_relative_path_conflict(conn, candidate):
        mark_relink_candidate_conflict(conn, candidate_id)
        conn.commit()
        raise ValueError("target relative path is already used by another asset")
    apply_relink_candidate_to_asset(conn, candidate)
    mark_relink_candidate_accepted(conn, candidate)
    mark_coverage_snapshots_stale(conn, root_id=candidate["root_id"], reason="relink:accept_candidate")
    conn.commit()
    return dict(relink_candidate(conn, candidate_id))


def reject_relink_candidate(conn, candidate_id: str) -> RelinkCandidateDto:
    candidate = relink_candidate(conn, candidate_id)
    if not candidate:
        raise NotFoundError("relink candidate not found")
    mark_relink_candidate_rejected(conn, candidate_id)
    conn.commit()
    return dict(relink_candidate(conn, candidate_id))

