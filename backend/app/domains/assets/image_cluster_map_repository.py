from __future__ import annotations

import math
import sqlite3
from typing import Any

from backend.app.domains.assets.image_cluster_query_batches import iter_image_cluster_query_batches



def canonicalize_existing_result_group_ids(
    conn: sqlite3.Connection,
    run_id: str,
    result: dict[str, Any],
) -> None:
    rows = conn.execute(
        """
        SELECT g.group_id, g.representative_asset_id, m.asset_id
        FROM image_cluster_groups g
        LEFT JOIN image_cluster_members m ON m.group_id=g.group_id
        WHERE g.run_id=?
        ORDER BY g.group_id, m.rank
        """,
        (run_id,),
    ).fetchall()
    stored: dict[str, dict[str, Any]] = {}
    for row in rows:
        group_id = str(row["group_id"])
        entry = stored.setdefault(
            group_id,
            {
                "representative_asset_id": str(row["representative_asset_id"] or ""),
                "members": [],
            },
        )
        if row["asset_id"]:
            entry["members"].append(str(row["asset_id"]))
    group_id_by_signature = {
        (
            str(group["representative_asset_id"]),
            tuple(sorted(str(asset_id) for asset_id in group["members"])),
        ): group_id
        for group_id, group in stored.items()
    }
    old_to_new: dict[str, str] = {}
    for cluster in result.get("clusters") or []:
        old_id = str(cluster.get("cluster_id") or "")
        signature = (
            str(cluster.get("representative_asset_id") or ""),
            tuple(sorted(str(asset_id) for asset_id in cluster.get("members") or [])),
        )
        group_id = old_id if old_id in stored else group_id_by_signature.get(signature)
        if not group_id:
            continue
        old_to_new[old_id] = group_id
        cluster["cluster_id"] = group_id
        cluster["group_id"] = group_id
    rewrite_map_cluster_ids(result, old_to_new)


def rewrite_map_cluster_ids(result: dict[str, Any], old_to_new: dict[str, str]) -> None:
    for node in result.get("map_nodes") or []:
        old_id = str(node.get("cluster_id") or "")
        if old_id in old_to_new:
            node["cluster_id"] = old_to_new[old_id]
    for edge in result.get("map_edges") or []:
        old_id = str(edge.get("cluster_id") or "")
        if old_id in old_to_new:
            edge["cluster_id"] = old_to_new[old_id]


def persist_map_result(conn: sqlite3.Connection, run_id: str, result: dict[str, Any]) -> None:
    if not any(key in result for key in ("map_layout", "map_nodes", "map_edges")):
        return

    layout = result.get("map_layout")
    nodes = list(result.get("map_nodes") or [])
    edges = list(result.get("map_edges") or [])
    conn.execute("DELETE FROM image_cluster_map_edges WHERE run_id=?", (run_id,))
    conn.execute("DELETE FROM image_cluster_map_nodes WHERE run_id=?", (run_id,))
    conn.execute("DELETE FROM image_cluster_map_layouts WHERE run_id=?", (run_id,))

    if isinstance(layout, dict):
        conn.execute(
            """
            INSERT INTO image_cluster_map_layouts(
              run_id, method, random_seed, coordinate_space, point_count
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                run_id,
                str(layout.get("method") or "unknown"),
                _optional_int(layout.get("random_seed")),
                str(layout.get("coordinate_space") or "unit_cube"),
                _point_count(layout.get("point_count"), default=len(nodes)),
            ),
        )

    valid_group_ids = {
        str(row["group_id"])
        for row in conn.execute(
            "SELECT group_id FROM image_cluster_groups WHERE run_id=?",
            (run_id,),
        ).fetchall()
    }
    requested_asset_ids = {
        str(node.get("asset_id"))
        for node in nodes
        if node.get("asset_id")
    }
    for edge in edges:
        if edge.get("source_asset_id"):
            requested_asset_ids.add(str(edge["source_asset_id"]))
        if edge.get("target_asset_id"):
            requested_asset_ids.add(str(edge["target_asset_id"]))
    available_asset_ids = _available_asset_ids(conn, sorted(requested_asset_ids))

    written_node_ids: set[str] = set()
    for rank, node in enumerate(nodes):
        asset_id = str(node.get("asset_id") or "")
        if asset_id not in available_asset_ids:
            continue
        conn.execute(
            """
            INSERT OR REPLACE INTO image_cluster_map_nodes(
              run_id, asset_id, group_id, role, x, y, z,
              similarity_to_representative, rank
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                asset_id,
                _valid_group_id(node.get("cluster_id"), valid_group_ids),
                str(node.get("role") or "member"),
                _coordinate(node.get("x")),
                _coordinate(node.get("y")),
                _coordinate(node.get("z")),
                _optional_float(node.get("similarity_to_representative")),
                rank,
            ),
        )
        written_node_ids.add(asset_id)
    for rank, edge in enumerate(edges):
        source_id = str(edge.get("source_asset_id") or "")
        target_id = str(edge.get("target_asset_id") or "")
        if source_id not in written_node_ids or target_id not in written_node_ids:
            continue
        similarity = _optional_float(edge.get("similarity"))
        conn.execute(
            """
            INSERT OR REPLACE INTO image_cluster_map_edges(
              run_id, group_id, source_asset_id, target_asset_id, similarity, rank
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                _valid_group_id(edge.get("cluster_id"), valid_group_ids),
                source_id,
                target_id,
                similarity if similarity is not None else 0.0,
                rank,
            ),
        )


def map_payload_for_run(
    conn: sqlite3.Connection,
    run_id: str,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], list[dict[str, Any]]]:
    layout_row = conn.execute(
        """
        SELECT method, random_seed, coordinate_space, point_count
        FROM image_cluster_map_layouts
        WHERE run_id=?
        """,
        (run_id,),
    ).fetchone()
    layout = None
    if layout_row:
        layout = {
            "method": str(layout_row["method"]),
            "random_seed": _optional_int(layout_row["random_seed"]),
            "coordinate_space": str(layout_row["coordinate_space"] or "unit_cube"),
            "point_count": int(layout_row["point_count"] or 0),
        }
    nodes = [
        {
            "asset_id": str(row["asset_id"]),
            "cluster_id": str(row["group_id"]) if row["group_id"] else None,
            "role": str(row["role"]),
            "x": float(row["x"]),
            "y": float(row["y"]),
            "z": float(row["z"]),
            "similarity_to_representative": _optional_float(row["similarity_to_representative"]),
        }
        for row in conn.execute(
            """
            SELECT asset_id, group_id, role, x, y, z, similarity_to_representative
            FROM image_cluster_map_nodes
            WHERE run_id=?
            ORDER BY rank, asset_id
            """,
            (run_id,),
        ).fetchall()
    ]
    edges = [
        {
            "cluster_id": str(row["group_id"]) if row["group_id"] else None,
            "source_asset_id": str(row["source_asset_id"]),
            "target_asset_id": str(row["target_asset_id"]),
            "similarity": float(row["similarity"]),
        }
        for row in conn.execute(
            """
            SELECT group_id, source_asset_id, target_asset_id, similarity
            FROM image_cluster_map_edges
            WHERE run_id=?
            ORDER BY rank, source_asset_id, target_asset_id
            """,
            (run_id,),
        ).fetchall()
    ]
    return layout, nodes, edges


def _available_asset_ids(conn: sqlite3.Connection, asset_ids: list[str]) -> set[str]:
    if not asset_ids:
        return set()
    available: set[str] = set()
    for batch in iter_image_cluster_query_batches(asset_ids):
        placeholders = ",".join("?" for _item in batch)
        rows = conn.execute(
            f"SELECT asset_id FROM assets WHERE asset_id IN ({placeholders})",
            batch,
        ).fetchall()
        available.update(str(row["asset_id"]) for row in rows)
    return available


def _valid_group_id(value: Any, valid_group_ids: set[str]) -> str | None:
    group_id = str(value or "")
    return group_id if group_id in valid_group_ids else None


def _coordinate(value: Any) -> float:
    coordinate = _optional_float(value)
    if coordinate is None:
        return 0.5
    return min(1.0, max(0.0, coordinate))


def _point_count(value: Any, *, default: int) -> int:
    point_count = _optional_int(value)
    return max(0, default if point_count is None else point_count)


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


__all__ = [
    "canonicalize_existing_result_group_ids",
    "map_payload_for_run",
    "persist_map_result",
    "rewrite_map_cluster_ids",
]
