from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

from backend.app.core.errors import NotFoundError
from backend.app.core.ids import new_id
from backend.app.domains.assets.image_cluster_map_repository import (
    canonicalize_existing_result_group_ids,
    map_payload_for_run,
    persist_map_result,
    rewrite_map_cluster_ids,
)
from backend.app.domains.assets.image_cluster_query_batches import iter_image_cluster_query_batches


GROUP_STATUS_PRIORITY = {"ignored": 4, "fixed": 3, "saved": 2, "reviewed": 1, "active": 0}


def create_run_from_result(conn: sqlite3.Connection, result: dict[str, Any]) -> str:
    job_id = str(result.get("job_id") or "")
    root_id = str(result.get("root_id") or "")
    if not job_id or not root_id:
        raise ValueError("image cluster result must include job_id and root_id")
    existing = get_run_by_job_id(conn, job_id)
    if existing:
        run_id = str(existing["run_id"])
        result["run_id"] = run_id
        canonicalize_existing_result_group_ids(conn, run_id, result)
        persist_map_result(conn, run_id, result)
        _overlay_group_state_on_result(conn, run_id, result)
        return run_id

    settings_hash = settings_hash_from_result(result)
    run_id = f"run_{_stable_hash([job_id, result.get('generated_at'), result.get('scope_hash')])[:12]}"
    result["run_id"] = run_id
    profile = dict(result.get("similarity_profile") or {})
    weights = dict((profile.get("weights") or result.get("similarity_weights") or {}))
    warnings = list(result.get("warnings") or [])
    summary = _summary_from_result(result)
    conn.execute(
        """
        INSERT INTO image_cluster_runs(
          run_id, job_id, root_id, scope_hash, scope_label, settings_hash,
          model_id, qdrant_collection, tightness, similarity_preset,
          similarity_weights_json, algorithm_mode, status, generated_at,
          summary_json, warnings_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'completed', ?, ?, ?)
        """,
        (
            run_id,
            job_id,
            root_id,
            str(result.get("scope_hash") or ""),
            str(result.get("scope_label") or ""),
            settings_hash,
            str(result.get("model_id") or ""),
            str(result.get("qdrant_collection") or ""),
            str(result.get("tightness") or "standard"),
            str(profile.get("preset") or "balanced_visual"),
            _json_dumps(weights),
            result.get("algorithm_mode"),
            str(result.get("generated_at") or ""),
            _json_dumps(summary),
            _json_dumps(warnings),
        ),
    )
    previous_groups = _previous_groups_for_canonical_match(
        conn,
        root_id=root_id,
        scope_hash=str(result.get("scope_hash") or ""),
        settings_hash=settings_hash,
        exclude_run_id=run_id,
    )
    used_canonicals: set[str] = set()
    content_signatures = _content_signatures(conn, _all_cluster_member_ids(result))
    old_to_new_group_ids: dict[str, str] = {}
    updated_clusters: list[dict[str, Any]] = []
    for index, cluster in enumerate(list(result.get("clusters") or []), start=1):
        stored = _persist_group(
            conn,
            result=result,
            cluster=cluster,
            cluster_number=index,
            previous_groups=previous_groups,
            used_canonicals=used_canonicals,
            content_signatures=content_signatures,
        )
        old_to_new_group_ids[str(cluster.get("cluster_id") or "")] = stored["cluster_id"]
        updated_clusters.append(stored)
    result["clusters"] = updated_clusters
    rewrite_map_cluster_ids(result, old_to_new_group_ids)
    persist_map_result(conn, run_id, result)
    apply_decisions_to_run(conn, run_id, root_id)
    _overlay_group_state_on_result(conn, run_id, result)
    return run_id


def overlay_group_state_on_result(conn: sqlite3.Connection, run_id: str, result: dict[str, Any]) -> None:
    _overlay_group_state_on_result(conn, run_id, result)


def settings_hash_from_result(result: dict[str, Any]) -> str:
    profile = dict(result.get("similarity_profile") or {})
    return _stable_hash(
        {
            "model_id": result.get("model_id"),
            "qdrant_collection": result.get("qdrant_collection"),
            "tightness": result.get("tightness"),
            "preset": profile.get("preset"),
            "weights": profile.get("weights"),
            "algorithm_mode": result.get("algorithm_mode"),
        }
    )


def get_run_by_job_id(conn: sqlite3.Connection, job_id: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM image_cluster_runs WHERE job_id=?", (job_id,)).fetchone()
    return dict(row) if row else None


def get_run(conn: sqlite3.Connection, run_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM image_cluster_runs WHERE run_id=?", (run_id,)).fetchone()
    if not row:
        raise NotFoundError("聚类 run 不存在")
    return _run_response(dict(row), status_counts=run_status_counts(conn, run_id))


def list_runs(conn: sqlite3.Connection, root_id: str, *, scope_hash: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    params: list[Any] = [root_id]
    where = "root_id=?"
    if scope_hash:
        where += " AND scope_hash=?"
        params.append(scope_hash)
    params.append(max(1, int(limit or 20)))
    rows = conn.execute(
        f"""
        SELECT *
        FROM image_cluster_runs
        WHERE {where}
        ORDER BY datetime(generated_at) DESC, datetime(created_at) DESC
        LIMIT ?
        """,
        params,
    ).fetchall()
    return [_run_response(dict(row), status_counts=run_status_counts(conn, str(row["run_id"]))) for row in rows]


def run_status_counts(conn: sqlite3.Connection, run_id: str) -> dict[str, int]:
    rows = conn.execute(
        """
        SELECT status, reviewed, COUNT(*) AS count
        FROM image_cluster_groups
        WHERE run_id=?
        GROUP BY status, reviewed
        """,
        (run_id,),
    ).fetchall()
    counts = {"active": 0, "ignored": 0, "fixed": 0, "saved": 0, "reviewed": 0, "total": 0}
    for row in rows:
        status = str(row["status"] or "active")
        count = int(row["count"] or 0)
        counts[status] = counts.get(status, 0) + count
        if int(row["reviewed"] or 0):
            counts["reviewed"] = counts.get("reviewed", 0) + count
        counts["total"] += count
    return counts


def list_groups(
    conn: sqlite3.Connection,
    run_id: str,
    *,
    status: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    safe_page, safe_page_size = _bounded_page(page, page_size)
    run = _run_row(conn, run_id)
    where = "run_id=?"
    params: list[Any] = [run_id]
    if status and status != "all":
        if status == "pending":
            where += " AND status='active' AND reviewed=0"
        elif status == "reviewed":
            where += " AND reviewed=1"
        else:
            where += " AND status=?"
            params.append(status)
    total = int(conn.execute(f"SELECT COUNT(*) AS count FROM image_cluster_groups WHERE {where}", params).fetchone()["count"])
    rows = conn.execute(
        f"""
        SELECT *
        FROM image_cluster_groups
        WHERE {where}
        ORDER BY
          CASE status
            WHEN 'active' THEN 0
            WHEN 'fixed' THEN 1
            WHEN 'saved' THEN 2
            WHEN 'reviewed' THEN 3
            WHEN 'ignored' THEN 4
            ELSE 5
          END,
          size DESC,
          label
        LIMIT ? OFFSET ?
        """,
        [*params, safe_page_size, (safe_page - 1) * safe_page_size],
    ).fetchall()
    return {
        "run": _run_response(dict(run), status_counts=run_status_counts(conn, run_id)),
        "page": safe_page,
        "page_size": safe_page_size,
        "total": total,
        "items": [_cluster_payload(conn, dict(row), preview_limit=12) for row in rows],
    }


def get_group(conn: sqlite3.Connection, run_id: str, group_id: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM image_cluster_groups WHERE run_id=? AND group_id=?",
        (run_id, group_id),
    ).fetchone()
    if not row:
        raise NotFoundError("聚类簇不存在")
    return _cluster_payload(conn, dict(row), preview_limit=80)


def group_member_ids(conn: sqlite3.Connection, run_id: str, group_id: str, asset_ids: list[str] | None = None) -> list[str]:
    if asset_ids is not None:
        requested = [str(asset_id) for asset_id in asset_ids if str(asset_id)]
        if not requested:
            return []
        rows: list[Any] = []
        for batch in iter_image_cluster_query_batches(list(dict.fromkeys(requested))):
            placeholders = ",".join("?" for _item in batch)
            rows.extend(
                conn.execute(
                    f"""
                    SELECT asset_id, rank
                    FROM image_cluster_members
                    WHERE run_id=? AND group_id=? AND availability_status='available'
                      AND asset_id IN ({placeholders})
                    """,
                    [run_id, group_id, *batch],
                ).fetchall()
            )
        rows.sort(key=lambda row: int(row["rank"] or 0))
    else:
        rows = conn.execute(
            """
            SELECT asset_id
            FROM image_cluster_members
            WHERE run_id=? AND group_id=? AND availability_status='available'
            ORDER BY rank
            """,
            (run_id, group_id),
        ).fetchall()
    return [str(row["asset_id"]) for row in rows]


def group_explanation(conn: sqlite3.Connection, run_id: str, group_id: str) -> dict[str, Any]:
    group = get_group(conn, run_id, group_id)
    rows = conn.execute(
        """
        SELECT source_asset_id, target_asset_id, similarity, explanation_json
        FROM image_cluster_edges
        WHERE run_id=? AND group_id=?
        ORDER BY rank
        LIMIT 100
        """,
        (run_id, group_id),
    ).fetchall()
    edges: list[dict[str, Any]] = []
    warnings: list[str] = []
    for row in rows:
        explanation = _json_loads(row["explanation_json"], {})
        if not isinstance(explanation, dict):
            explanation = {}
            warnings.append("某条边的解释结构损坏，已跳过。")
        edges.append(
            {
                "source_asset_id": str(row["source_asset_id"]),
                "target_asset_id": str(row["target_asset_id"]),
                "similarity": float(row["similarity"]),
                "explanation": explanation,
            }
        )
    return {
        "run_id": run_id,
        "group_id": group_id,
        "representative_asset_id": group.get("representative_asset_id"),
        "summary": _group_explanation_summary(edges),
        "edges": edges,
        "warnings": warnings,
    }


def record_group_decision(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    group_id: str,
    decision: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    run = _run_row(conn, run_id)
    row = conn.execute(
        "SELECT * FROM image_cluster_groups WHERE run_id=? AND group_id=?",
        (run_id, group_id),
    ).fetchone()
    if not row:
        raise NotFoundError("聚类簇不存在")
    group = dict(row)
    decision_id = new_id()
    conn.execute(
        """
        INSERT INTO image_cluster_decisions(decision_id, root_id, run_id, target_type, target_key, decision, payload_json)
        VALUES (?, ?, ?, 'canonical_group', ?, ?, ?)
        """,
        (
            decision_id,
            str(run["root_id"]),
            run_id,
            str(group["canonical_group_id"]),
            decision,
            _json_dumps({**(payload or {}), "group_id": group_id}),
        ),
    )
    apply_decisions_to_run(conn, run_id, str(run["root_id"]))
    return {
        "decision_id": decision_id,
        "run_id": run_id,
        "group_id": group_id,
        "decision": decision,
        "group": get_group(conn, run_id, group_id),
    }


def record_pair_decision(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    group_id: str,
    source_asset_id: str,
    target_asset_id: str,
    decision: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    run = _run_row(conn, run_id)
    ordered = sorted([str(source_asset_id), str(target_asset_id)])
    decision_id = new_id()
    conn.execute(
        """
        INSERT INTO image_cluster_decisions(decision_id, root_id, run_id, target_type, target_key, decision, payload_json)
        VALUES (?, ?, ?, 'pair', ?, ?, ?)
        """,
        (
            decision_id,
            str(run["root_id"]),
            run_id,
            "|".join(ordered),
            decision,
            _json_dumps({**(payload or {}), "group_id": group_id}),
        ),
    )
    return {
        "decision_id": decision_id,
        "run_id": run_id,
        "group_id": group_id,
        "decision": decision,
        "target_type": "pair",
        "target_key": "|".join(ordered),
    }


def apply_decisions_to_run(conn: sqlite3.Connection, run_id: str, root_id: str | None = None) -> None:
    run = _run_row(conn, run_id)
    root = root_id or str(run["root_id"])
    groups = conn.execute("SELECT * FROM image_cluster_groups WHERE run_id=?", (run_id,)).fetchall()
    for row in groups:
        group = dict(row)
        state = _decision_state_for_group(conn, root, group)
        conn.execute(
            """
            UPDATE image_cluster_groups
            SET status=?, reviewed=?, collection_id=?, updated_at=CURRENT_TIMESTAMP
            WHERE group_id=?
            """,
            (
                state["status"],
                1 if state["reviewed"] else 0,
                state.get("collection_id"),
                str(group["group_id"]),
            ),
        )


def write_action_batch(
    conn: sqlite3.Connection,
    *,
    root_id: str,
    run_id: str | None,
    action: str,
    status: str,
    request: dict[str, Any],
    result: dict[str, Any],
) -> dict[str, Any]:
    batch_id = new_id()
    conn.execute(
        """
        INSERT INTO image_cluster_action_batches(batch_id, root_id, run_id, action, status, request_json, result_json)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (batch_id, root_id, run_id, action, status, _json_dumps(request), _json_dumps(result)),
    )
    return {
        "batch_id": batch_id,
        "root_id": root_id,
        "run_id": run_id,
        "action": action,
        "status": status,
        "request": request,
        "result": result,
    }


def result_payload_for_run(conn: sqlite3.Connection, run_id: str) -> dict[str, Any]:
    run = _run_row(conn, run_id)
    clusters = [
        _cluster_payload(conn, dict(row), preview_limit=12)
        for row in conn.execute(
            """
            SELECT *
            FROM image_cluster_groups
            WHERE run_id=?
            ORDER BY size DESC, label
            """,
            (run_id,),
        ).fetchall()
    ]
    summary = _json_loads(run["summary_json"], {})
    warnings = _json_loads(run["warnings_json"], [])
    map_layout, map_nodes, map_edges = map_payload_for_run(conn, run_id)
    return {
        "version": 2,
        "run_id": run_id,
        "job_id": run["job_id"],
        "root_id": run["root_id"],
        "generated_at": run["generated_at"],
        "scope_hash": run["scope_hash"],
        "scope_label": run["scope_label"],
        "model_id": run["model_id"],
        "qdrant_collection": run["qdrant_collection"],
        "tightness": run["tightness"],
        "similarity_profile": {
            "preset": run["similarity_preset"],
            "preset_label": run["similarity_preset"],
            "weights": _json_loads(run["similarity_weights_json"], {}),
            "weight_source": "custom",
            "active_features": list(_json_loads(run["similarity_weights_json"], {}).keys()),
        },
        "algorithm_mode": run["algorithm_mode"],
        "total_images": int(summary.get("total_images") or 0),
        "vector_images": int(summary.get("vector_images") or 0),
        "missing_vectors": int(summary.get("missing_vectors") or 0),
        "clustered_images": int(summary.get("clustered_images") or 0),
        "singleton_images": int(summary.get("singleton_images") or 0),
        "cluster_count": int(summary.get("cluster_count") or len(clusters)),
        "warnings": warnings if isinstance(warnings, list) else [],
        "map_layout": map_layout,
        "map_nodes": map_nodes,
        "map_edges": map_edges,
        "clusters": clusters,
        "singletons": [node["asset_id"] for node in map_nodes if node["role"] == "singleton"],
    }


def _persist_group(
    conn: sqlite3.Connection,
    *,
    result: dict[str, Any],
    cluster: dict[str, Any],
    cluster_number: int,
    previous_groups: list[dict[str, Any]],
    used_canonicals: set[str],
    content_signatures: dict[str, str],
) -> dict[str, Any]:
    run_id = str(result["run_id"])
    members = [str(asset_id) for asset_id in cluster.get("members") or [] if str(asset_id)]
    representative_id = str(cluster.get("representative_asset_id") or (members[0] if members else ""))
    group_id = f"grp_{_stable_hash([run_id, sorted(members)[:20], representative_id, result.get('tightness'), _preset(result)])[:12]}"
    canonical_group_id = _canonical_group_id(
        root_id=str(result.get("root_id") or ""),
        members=members,
        representative_asset_id=representative_id,
        previous_groups=previous_groups,
        used_canonicals=used_canonicals,
    )
    used_canonicals.add(canonical_group_id)
    label = str(cluster.get("label") or f"簇 {cluster_number}")
    conn.execute(
        """
        INSERT INTO image_cluster_groups(
          group_id, run_id, canonical_group_id, label, representative_asset_id,
          size, average_similarity, max_similarity, edge_count
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            group_id,
            run_id,
            canonical_group_id,
            label,
            representative_id or None,
            int(cluster.get("size") or len(members)),
            cluster.get("average_similarity"),
            cluster.get("max_similarity"),
            int(cluster.get("edge_count") or len(cluster.get("preview_edges") or [])),
        ),
    )
    similarities = dict(cluster.get("similarity_to_representative") or {})
    for rank, asset_id in enumerate(members):
        conn.execute(
            """
            INSERT INTO image_cluster_members(
              run_id, group_id, asset_id, role, rank, similarity_to_representative,
              content_signature_at_run, availability_status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'available')
            """,
            (
                run_id,
                group_id,
                asset_id,
                "representative" if asset_id == representative_id else "member",
                rank,
                _optional_float(similarities.get(asset_id)),
                content_signatures.get(asset_id),
            ),
        )
    for rank, edge in enumerate(list(cluster.get("preview_edges") or [])):
        source_id = str(edge.get("source_asset_id") or "")
        target_id = str(edge.get("target_asset_id") or "")
        if not source_id or not target_id:
            continue
        similarity = float(edge.get("similarity") or 0)
        conn.execute(
            """
            INSERT OR REPLACE INTO image_cluster_edges(
              run_id, group_id, source_asset_id, target_asset_id, similarity, rank, explanation_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                group_id,
                source_id,
                target_id,
                similarity,
                rank,
                _json_dumps(_edge_explanation(result, source_id, target_id, similarity)),
            ),
        )
    stored = {**cluster}
    stored["cluster_id"] = group_id
    stored["canonical_group_id"] = canonical_group_id
    stored["label"] = label
    stored["status"] = "active"
    stored["reviewed"] = False
    stored["collection_id"] = None
    return stored


def _canonical_group_id(
    *,
    root_id: str,
    members: list[str],
    representative_asset_id: str,
    previous_groups: list[dict[str, Any]],
    used_canonicals: set[str],
) -> str:
    member_set = set(members)
    best: tuple[float, dict[str, Any]] | None = None
    for previous in previous_groups:
        canonical = str(previous.get("canonical_group_id") or "")
        if canonical in used_canonicals:
            continue
        previous_members = set(str(asset_id) for asset_id in previous.get("members") or [])
        if not member_set or not previous_members:
            continue
        overlap = len(member_set & previous_members) / len(member_set | previous_members)
        same_representative = representative_asset_id and representative_asset_id == previous.get("representative_asset_id")
        if overlap >= 0.6 or (same_representative and overlap >= 0.4):
            if best is None or overlap > best[0]:
                best = (overlap, previous)
    if best:
        return str(best[1]["canonical_group_id"])
    return f"cgrp_{_stable_hash([root_id, sorted(members)[:20], representative_asset_id])[:12]}"


def _previous_groups_for_canonical_match(
    conn: sqlite3.Connection,
    *,
    root_id: str,
    scope_hash: str,
    settings_hash: str,
    exclude_run_id: str,
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT g.*, r.scope_hash, r.settings_hash
        FROM image_cluster_groups g
        JOIN image_cluster_runs r ON r.run_id=g.run_id
        WHERE r.root_id=?
          AND g.run_id<>?
        ORDER BY
          CASE WHEN r.scope_hash=? AND r.settings_hash=? THEN 0 ELSE 1 END,
          datetime(r.generated_at) DESC,
          datetime(g.created_at) DESC
        LIMIT 200
        """,
        (root_id, exclude_run_id, scope_hash, settings_hash),
    ).fetchall()
    groups: list[dict[str, Any]] = []
    for row in rows:
        group = dict(row)
        group["members"] = [
            str(member["asset_id"])
            for member in conn.execute(
                "SELECT asset_id FROM image_cluster_members WHERE group_id=? ORDER BY rank",
                (str(row["group_id"]),),
            ).fetchall()
        ]
        groups.append(group)
    return groups


def _cluster_payload(conn: sqlite3.Connection, group: dict[str, Any], *, preview_limit: int) -> dict[str, Any]:
    member_rows = conn.execute(
        """
        SELECT *
        FROM image_cluster_members
        WHERE group_id=?
        ORDER BY rank
        """,
        (str(group["group_id"]),),
    ).fetchall()
    members = [str(row["asset_id"]) for row in member_rows]
    preview_ids = members[: max(1, int(preview_limit))]
    similarities = {
        str(row["asset_id"]): _optional_float(row["similarity_to_representative"])
        for row in member_rows
    }
    edges = [
        {
            "source_asset_id": str(row["source_asset_id"]),
            "target_asset_id": str(row["target_asset_id"]),
            "similarity": float(row["similarity"]),
        }
        for row in conn.execute(
            """
            SELECT source_asset_id, target_asset_id, similarity
            FROM image_cluster_edges
            WHERE group_id=?
            ORDER BY rank
            LIMIT 24
            """,
            (str(group["group_id"]),),
        ).fetchall()
    ]
    return {
        "cluster_id": str(group["group_id"]),
        "group_id": str(group["group_id"]),
        "canonical_group_id": str(group["canonical_group_id"]),
        "label": str(group["label"]),
        "status": str(group["status"] or "active"),
        "reviewed": bool(group.get("reviewed")),
        "collection_id": group.get("collection_id"),
        "size": int(group["size"]),
        "average_similarity": group.get("average_similarity"),
        "max_similarity": group.get("max_similarity"),
        "representative_asset_id": group.get("representative_asset_id"),
        "members": members,
        "preview_node_asset_ids": preview_ids,
        "similarity_to_representative": similarities,
        "preview_edges": edges,
        "edge_count": int(group.get("edge_count") or len(edges)),
    }


def _decision_state_for_group(conn: sqlite3.Connection, root_id: str, group: dict[str, Any]) -> dict[str, Any]:
    rows = conn.execute(
        """
        SELECT decision, payload_json
        FROM image_cluster_decisions
        WHERE root_id=?
          AND (
            (target_type='canonical_group' AND target_key=?)
            OR (target_type='group' AND target_key=?)
          )
        ORDER BY rowid
        """,
        (root_id, str(group["canonical_group_id"]), str(group["group_id"])),
    ).fetchall()
    status = "active"
    reviewed = False
    collection_id = None
    for row in rows:
        decision = str(row["decision"])
        payload = _json_loads(row["payload_json"], {})
        if decision == "ignore":
            status = "ignored"
        elif decision == "unignore" and status == "ignored":
            status = "active"
        elif decision == "fix":
            status = "fixed"
        elif decision == "unfix" and status == "fixed":
            status = "active"
        elif decision == "save_collection":
            status = "saved"
            collection_id = payload.get("collection_id")
        elif decision == "review":
            reviewed = True
        elif decision == "unreview":
            reviewed = False
    return {"status": status, "reviewed": reviewed, "collection_id": collection_id}


def _overlay_group_state_on_result(conn: sqlite3.Connection, run_id: str, result: dict[str, Any]) -> None:
    rows = conn.execute("SELECT * FROM image_cluster_groups WHERE run_id=?", (run_id,)).fetchall()
    state_by_id = {str(row["group_id"]): dict(row) for row in rows}
    for cluster in result.get("clusters") or []:
        state = state_by_id.get(str(cluster.get("cluster_id") or ""))
        if not state:
            continue
        cluster["status"] = str(state.get("status") or "active")
        cluster["reviewed"] = bool(state.get("reviewed"))
        cluster["collection_id"] = state.get("collection_id")
        cluster["canonical_group_id"] = str(state.get("canonical_group_id") or "")


def _all_cluster_member_ids(result: dict[str, Any]) -> list[str]:
    asset_ids: list[str] = []
    for cluster in result.get("clusters") or []:
        asset_ids.extend(str(asset_id) for asset_id in cluster.get("members") or [] if str(asset_id))
    return sorted(set(asset_ids))


def _content_signatures(conn: sqlite3.Connection, asset_ids: list[str]) -> dict[str, str]:
    ids = [str(asset_id) for asset_id in asset_ids if str(asset_id)]
    if not ids:
        return {}
    rows: list[Any] = []
    for batch in iter_image_cluster_query_batches(list(dict.fromkeys(ids))):
        placeholders = ",".join("?" for _item in batch)
        rows.extend(
            conn.execute(
                f"SELECT asset_id, content_signature FROM assets WHERE asset_id IN ({placeholders})",
                batch,
            ).fetchall()
        )
    return {str(row["asset_id"]): str(row["content_signature"] or "") for row in rows}


def _edge_explanation(result: dict[str, Any], source_asset_id: str, target_asset_id: str, similarity: float) -> dict[str, Any]:
    normalized = dict((result.get("weighted_similarity_summary") or {}).get("normalized_weights") or {})
    availability = {
        str(item.get("feature_id")): item
        for item in (result.get("feature_availability") or [])
        if isinstance(item, dict)
    }
    features = []
    missing = []
    for feature_id, weight in normalized.items():
        item = availability.get(str(feature_id), {})
        available = bool(item.get("available", True))
        if not available:
            missing.append(str(feature_id))
        safe_weight = float(weight or 0)
        features.append(
            {
                "feature_id": str(feature_id),
                "label": str(item.get("label") or feature_id),
                "weight": safe_weight,
                "raw_score": round(float(similarity), 6) if available else None,
                "normalized_weight": safe_weight,
                "contribution": round(float(similarity) * safe_weight, 6) if available else 0,
                "available": available,
            }
        )
    features.sort(key=lambda item: float(item["contribution"]), reverse=True)
    top_labels = [feature["label"] for feature in features[:3] if feature.get("available")]
    return {
        "source_asset_id": source_asset_id,
        "target_asset_id": target_asset_id,
        "similarity": round(float(similarity), 6),
        "features": features,
        "missing_features": missing,
        "summary": f"{'、'.join(top_labels) if top_labels else '可用视觉特征'}贡献最高。",
        "caveats": [] if features else ["该结果来自旧缓存，缺少逐特征权重。"],
    }


def _group_explanation_summary(edges: list[dict[str, Any]]) -> str:
    if not edges:
        return "这个簇没有可展示的相似边。"
    feature_totals: dict[str, float] = {}
    labels: dict[str, str] = {}
    for edge in edges:
        explanation = edge.get("explanation") or {}
        for feature in explanation.get("features") or []:
            feature_id = str(feature.get("feature_id") or "")
            if not feature_id:
                continue
            feature_totals[feature_id] = feature_totals.get(feature_id, 0.0) + float(feature.get("contribution") or 0)
            labels[feature_id] = str(feature.get("label") or feature_id)
    if not feature_totals:
        return "这些图片在整体视觉相似度上最接近。"
    top = [labels[feature_id] for feature_id, _score in sorted(feature_totals.items(), key=lambda item: item[1], reverse=True)[:3]]
    return f"这个簇主要由{'、'.join(top)}推动相似判断。"


def _summary_from_result(result: dict[str, Any]) -> dict[str, int]:
    keys = ("total_images", "vector_images", "missing_vectors", "clustered_images", "singleton_images", "cluster_count")
    return {key: int(result.get(key) or 0) for key in keys}


def _run_response(row: dict[str, Any], *, status_counts: dict[str, int]) -> dict[str, Any]:
    return {
        "run_id": str(row["run_id"]),
        "job_id": row.get("job_id"),
        "root_id": str(row["root_id"]),
        "scope_hash": str(row["scope_hash"]),
        "scope_label": str(row["scope_label"]),
        "settings_hash": str(row["settings_hash"]),
        "model_id": str(row["model_id"]),
        "qdrant_collection": str(row["qdrant_collection"]),
        "tightness": str(row["tightness"]),
        "similarity_preset": str(row["similarity_preset"]),
        "similarity_weights": _json_loads(row["similarity_weights_json"], {}),
        "algorithm_mode": row.get("algorithm_mode"),
        "status": str(row["status"]),
        "generated_at": str(row["generated_at"]),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
        "summary": _json_loads(row["summary_json"], {}),
        "warnings": _json_loads(row["warnings_json"], []),
        "status_counts": status_counts,
    }


def _run_row(conn: sqlite3.Connection, run_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM image_cluster_runs WHERE run_id=?", (run_id,)).fetchone()
    if not row:
        raise NotFoundError("聚类 run 不存在")
    return dict(row)


def _bounded_page(page: int, page_size: int) -> tuple[int, int]:
    safe_page = max(1, int(page or 1))
    safe_page_size = min(max(1, int(page_size or 50)), 200)
    return safe_page, safe_page_size


def _preset(result: dict[str, Any]) -> str:
    return str((result.get("similarity_profile") or {}).get("preset") or "balanced_visual")


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _json_loads(value: Any, default: Any) -> Any:
    if value in (None, ""):
        return default
    try:
        return json.loads(str(value))
    except (TypeError, json.JSONDecodeError):
        return default


def _stable_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
