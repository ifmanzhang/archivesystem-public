from __future__ import annotations

import json
from typing import Any, Callable

from backend.app.domains.assets.asset_query_utils import format_segment_label
from backend.app.core.config import Settings
from backend.app.dtos.asset import AssetPublic
from backend.app.core.errors import NotFoundError
from backend.app.core.path_utils import normalize_folder_path, normalize_media_types, relative_path_in_folder, search_payload_filter
from backend.app.infrastructure.vector_store import VectorResult


PublicAssetFormatter = Callable[[Any], AssetPublic]


def search_text(
    *,
    settings: Settings,
    vector_store: Any,
    embedder: Any,
    release_embedder: Callable[[], None],
    conn,
    public_asset: PublicAssetFormatter,
    query: str,
    limit: int = 40,
    min_score: float | None = None,
    media_types: list[str] | None = None,
    root_id: str | None = None,
    folder_path: str | None = None,
) -> list[AssetPublic]:
    try:
        vector = embedder.embed_text(query)
    except Exception:
        release_embedder()
        raise
    threshold = settings.search_score_threshold if min_score is None else min_score
    normalized_media_types = normalize_media_types(media_types)
    payload_filter = search_payload_filter(normalized_media_types)
    requested_limit = min(limit, 100)
    scoped = bool(root_id or normalize_folder_path(folder_path))
    vector_limit = min(max(requested_limit * (8 if scoped else 1), 100 if scoped else requested_limit), 1000)
    results = vector_store.search_vector(
        settings.qdrant_collection,
        vector,
        vector_limit,
        threshold,
        payload_filter,
    )
    assets = assets_from_vector_results(
        conn,
        results,
        public_asset=public_asset,
        media_types=normalized_media_types,
        root_id=root_id,
        folder_path=folder_path,
    )
    if (normalized_media_types or scoped) and len(assets) < requested_limit:
        fallback_results = vector_store.search_vector(
            settings.qdrant_collection,
            vector,
            min(max(limit * 12, 250), 1000),
            threshold,
        )
        assets = assets_from_vector_results(
            conn,
            fallback_results,
            public_asset=public_asset,
            media_types=normalized_media_types,
            root_id=root_id,
            folder_path=folder_path,
        )
    return assets[:requested_limit]


def search_similar(
    *,
    settings: Settings,
    vector_store: Any,
    conn,
    public_asset: PublicAssetFormatter,
    asset_id: str,
    limit: int = 40,
    min_score: float | None = None,
    media_types: list[str] | None = None,
    root_id: str | None = None,
    folder_path: str | None = None,
) -> list[AssetPublic]:
    row = conn.execute(
        """
        SELECT embedding_id
        FROM embeddings
        WHERE asset_id=? AND status='active' AND qdrant_collection=?
        ORDER BY updated_at DESC
        LIMIT 1
        """,
        (asset_id, settings.qdrant_collection),
    ).fetchone()
    if not row:
        raise NotFoundError("该素材还没有可用的图像 embedding")
    threshold = settings.search_score_threshold if min_score is None else min_score
    normalized_media_types = normalize_media_types(media_types)
    payload_filter = search_payload_filter(normalized_media_types)
    requested_limit = min(limit, 100)
    scoped = bool(root_id or normalize_folder_path(folder_path))
    vector_limit = min(max(requested_limit * (8 if scoped else 1), 100 if scoped else requested_limit), 1000)
    results = vector_store.recommend_by_point(
        settings.qdrant_collection,
        row["embedding_id"],
        vector_limit,
        threshold,
        payload_filter,
    )
    assets = assets_from_vector_results(
        conn,
        results,
        public_asset=public_asset,
        media_types=normalized_media_types,
        root_id=root_id,
        folder_path=folder_path,
    )
    if (normalized_media_types or scoped) and len(assets) < requested_limit:
        fallback_results = vector_store.recommend_by_point(
            settings.qdrant_collection,
            row["embedding_id"],
            min(max(limit * 12, 250), 1000),
            threshold,
        )
        assets = assets_from_vector_results(
            conn,
            fallback_results,
            public_asset=public_asset,
            media_types=normalized_media_types,
            root_id=root_id,
            folder_path=folder_path,
        )
    return assets[:requested_limit]


def assets_from_vector_results(
    conn,
    results: list[VectorResult],
    *,
    public_asset: PublicAssetFormatter,
    media_types: list[str] | None = None,
    root_id: str | None = None,
    folder_path: str | None = None,
) -> list[AssetPublic]:
    output: list[AssetPublic] = []
    seen: set[str] = set()
    normalized_folder = normalize_folder_path(folder_path)
    for result in sorted(results, key=lambda item: item.score, reverse=True):
        asset_id = result.payload.get("asset_id")
        segment_id = result.payload.get("segment_id")
        result_key = str(segment_id or asset_id or "")
        if not asset_id or result_key in seen:
            continue
        if media_types and result.payload.get("media_type") and result.payload.get("media_type") not in media_types:
            continue
        row = conn.execute(
            """
            SELECT a.*, r.display_name AS root_name
            FROM assets a
            JOIN library_roots r ON r.root_id = a.root_id
            WHERE a.asset_id=? AND r.status='active'
            """,
            (asset_id,),
        ).fetchone()
        if row:
            if media_types and row["media_type"] not in media_types:
                continue
            if root_id and row["root_id"] != root_id:
                continue
            if normalized_folder and not relative_path_in_folder(row["relative_path"], normalized_folder):
                continue
            asset = public_asset(row)
            asset["score"] = float(result.score)
            asset["segment_id"] = segment_id
            asset["model_id"] = result.payload.get("model_id")
            asset["segment_type"] = result.payload.get("segment_type")
            if asset["segment_id"]:
                segment = conn.execute(
                    "SELECT segment_type, locator_json FROM segments WHERE segment_id=?",
                    (asset["segment_id"],),
                ).fetchone()
                if segment:
                    asset["segment_type"] = segment["segment_type"]
                    try:
                        locator = json.loads(segment["locator_json"] or "{}")
                    except Exception:
                        locator = {}
                    for key in ("shot_index", "start_ms", "end_ms", "keyframe_ms"):
                        if key in locator:
                            asset[key] = locator[key]
                    if asset["segment_type"] == "video_keyframe":
                        asset["segment_label"] = format_segment_label(
                            asset.get("shot_index"),
                            asset.get("start_ms"),
                            asset.get("end_ms"),
                        )
            output.append(asset)
            seen.add(result_key)
    return sorted(output, key=lambda asset: asset.get("score", 0.0), reverse=True)

