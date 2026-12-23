from __future__ import annotations

from backend.app.core.errors import NotFoundError
from backend.app.core.ids import new_id
from backend.app.dtos.asset import (
    BulkCollectionItemsResult,
    BulkTagResult,
    CatalogBulkFailure,
    CatalogCollection,
    CatalogTag,
    CollectionItemResult,
    CollectionWithItemsResult,
)
from backend.app.infrastructure.sqlite.database import rows_to_dicts


def replace_asset_tags(conn, asset_id: str, tags: list[str]) -> list[str]:
    clean_tags = sorted({tag.strip().lower() for tag in tags if tag.strip()})
    if not conn.execute("SELECT 1 FROM assets WHERE asset_id=?", (asset_id,)).fetchone():
        raise NotFoundError("asset not found")
    conn.execute("DELETE FROM asset_tags WHERE asset_id=?", (asset_id,))
    for tag in clean_tags:
        conn.execute("INSERT INTO asset_tags(asset_id, tag) VALUES (?, ?)", (asset_id, tag))
    return clean_tags


def bulk_update_asset_tags(conn, asset_ids: list[str], tags: list[str], *, mode: str = "append") -> BulkTagResult:
    clean_asset_ids = _unique_nonempty(asset_ids)
    clean_tags = sorted({tag.strip().lower() for tag in tags if tag.strip()})
    if mode not in {"append", "replace", "remove"}:
        raise ValueError("unsupported tag bulk mode")
    if not clean_tags:
        raise ValueError("tags cannot be empty")
    updated = 0
    failed: list[CatalogBulkFailure] = []
    for asset_id in clean_asset_ids:
        if not conn.execute("SELECT 1 FROM assets WHERE asset_id=?", (asset_id,)).fetchone():
            failed.append({"asset_id": asset_id, "error": "asset not found"})
            continue
        if mode == "replace":
            conn.execute("DELETE FROM asset_tags WHERE asset_id=?", (asset_id,))
            for tag in clean_tags:
                conn.execute("INSERT INTO asset_tags(asset_id, tag) VALUES (?, ?)", (asset_id, tag))
        elif mode == "append":
            for tag in clean_tags:
                conn.execute("INSERT OR IGNORE INTO asset_tags(asset_id, tag) VALUES (?, ?)", (asset_id, tag))
        else:
            placeholders = ",".join("?" for _tag in clean_tags)
            conn.execute(
                f"DELETE FROM asset_tags WHERE asset_id=? AND tag IN ({placeholders})",
                [asset_id, *clean_tags],
            )
        updated += 1
    return {"updated_count": updated, "failed": failed}


def list_tags(conn) -> list[CatalogTag]:
    return rows_to_dicts(
        conn.execute(
            "SELECT tag, COUNT(*) AS count FROM asset_tags GROUP BY tag ORDER BY tag",
        ).fetchall()
    )


def list_collections(conn) -> list[CatalogCollection]:
    return rows_to_dicts(
        conn.execute(
            """
            SELECT c.collection_id, c.name, c.created_at, COUNT(i.asset_id) AS count
            FROM collections c
            LEFT JOIN collection_items i ON i.collection_id = c.collection_id
            GROUP BY c.collection_id
            ORDER BY c.created_at DESC
            """
        ).fetchall()
    )


def create_collection(conn, name: str) -> CatalogCollection:
    collection_id = new_id()
    conn.execute(
        "INSERT INTO collections(collection_id, name) VALUES (?, ?)",
        (collection_id, name.strip()),
    )
    return dict(conn.execute("SELECT * FROM collections WHERE collection_id=?", (collection_id,)).fetchone())


def add_to_collection(conn, collection_id: str, asset_id: str) -> CollectionItemResult:
    conn.execute(
        "INSERT OR IGNORE INTO collection_items(collection_id, asset_id) VALUES (?, ?)",
        (collection_id, asset_id),
    )
    return {"collection_id": collection_id, "asset_id": asset_id}


def bulk_add_to_collection(conn, collection_id: str, asset_ids: list[str]) -> BulkCollectionItemsResult:
    if not conn.execute("SELECT 1 FROM collections WHERE collection_id=?", (collection_id,)).fetchone():
        raise NotFoundError("collection not found")
    clean_asset_ids = _unique_nonempty(asset_ids)
    added = 0
    skipped = 0
    failed: list[CatalogBulkFailure] = []
    for asset_id in clean_asset_ids:
        if not conn.execute("SELECT 1 FROM assets WHERE asset_id=?", (asset_id,)).fetchone():
            failed.append({"asset_id": asset_id, "error": "asset not found"})
            continue
        exists = conn.execute(
            "SELECT 1 FROM collection_items WHERE collection_id=? AND asset_id=?",
            (collection_id, asset_id),
        ).fetchone()
        if exists:
            skipped += 1
            continue
        conn.execute(
            "INSERT INTO collection_items(collection_id, asset_id) VALUES (?, ?)",
            (collection_id, asset_id),
        )
        added += 1
    return {
        "collection_id": collection_id,
        "added_count": added,
        "skipped_count": skipped,
        "failed": failed,
    }


def create_collection_with_items(conn, name: str, asset_ids: list[str]) -> CollectionWithItemsResult:
    collection = create_collection(conn, name)
    result = bulk_add_to_collection(conn, str(collection["collection_id"]), asset_ids)
    return {"collection": collection, **result}


def _unique_nonempty(values: list[str]) -> list[str]:
    output: list[str] = []
    seen: set[str] = set()
    for value in values:
        item = str(value).strip()
        if not item or item in seen:
            continue
        seen.add(item)
        output.append(item)
    return output
