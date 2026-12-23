from __future__ import annotations

from dataclasses import replace

from backend.app.domains.assets.asset_listing_query import AssetFilterQuery, build_asset_filter_scope


def coverage_filter_scope(filters: AssetFilterQuery):
    selected_media_types = [item for item in (filters.media_types or ["image"]) if item in {"image", "video"}]
    return build_asset_filter_scope(replace(filters, media_types=selected_media_types))
