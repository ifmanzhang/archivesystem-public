from __future__ import annotations

from typing import Any

from backend.app.infrastructure.sqlite.database import rows_to_dicts
from backend.app.dtos.asset import AssetFilterBucket


def facet(
    conn,
    column: str,
    base_clauses: list[str] | None = None,
    base_params: list[Any] | None = None,
) -> list[AssetFilterBucket]:
    clauses = [*(base_clauses or []), f"{column} IS NOT NULL", f"{column} != ''"]
    params = list(base_params or [])
    where = " AND ".join(clauses)
    rows = conn.execute(
        f"""
        SELECT {column} AS value, COUNT(*) AS count
        FROM assets a
        JOIN library_roots r ON r.root_id = a.root_id
        WHERE {where}
        GROUP BY {column}
        ORDER BY count DESC, value ASC
        LIMIT 200
        """,
        params,
    ).fetchall()
    return rows_to_dicts(rows)


def shot_date_facet(
    conn,
    part: str,
    base_clauses: list[str] | None = None,
    base_params: list[Any] | None = None,
) -> list[AssetFilterBucket]:
    expressions = {
        "year": "a.shot_year",
        "month": "a.shot_month",
        "day": "a.shot_day",
    }
    expression = expressions[part]
    clauses = [*(base_clauses or []), f"{expression} IS NOT NULL", f"{expression} != ''"]
    params = list(base_params or [])
    where = " AND ".join(clauses)
    rows = conn.execute(
        f"""
        SELECT {expression} AS value, COUNT(*) AS count
        FROM assets a
        JOIN library_roots r ON r.root_id = a.root_id
        WHERE {where}
        GROUP BY value
        HAVING value IS NOT NULL AND value != ''
        ORDER BY value ASC
        LIMIT 200
        """,
        params,
    ).fetchall()
    return rows_to_dicts(rows)


def add_multivalue_filter(
    clauses: list[str],
    params: list[Any],
    expression: str,
    include_values: list[str] | None,
    exclude_values: list[str] | None,
) -> None:
    include = [value for value in (include_values or []) if value]
    exclude = [value for value in (exclude_values or []) if value]
    if include:
        placeholders = ",".join("?" for _ in include)
        clauses.append(f"{expression} IN ({placeholders})")
        params.extend(include)
    if exclude:
        placeholders = ",".join("?" for _ in exclude)
        clauses.append(f"({expression} IS NULL OR {expression} NOT IN ({placeholders}))")
        params.extend(exclude)

