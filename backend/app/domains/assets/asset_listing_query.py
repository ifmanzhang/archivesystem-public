from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any, Mapping, TypedDict

from backend.app.domains.assets.asset_filters import add_multivalue_filter
from backend.app.domains.assets.asset_query_utils import non_system_asset_clauses
from backend.app.media_types import RAW_EXTENSIONS
from backend.app.core.path_utils import folder_range_condition, normalize_folder_path, normalize_media_types


class AssetListingScope(TypedDict):
    clauses: list[str]
    params: list[Any]
    joins: str
    normalized_media_types: list[str]


@dataclass(frozen=True, slots=True)
class AssetFilterQuery:
    query: str | None = None
    media_type: str | None = None
    media_types: list[str] | None = None
    tag: str | None = None
    camera_make: str | None = None
    camera_model: str | None = None
    lens_model: str | None = None
    shot_from: str | None = None
    shot_to: str | None = None
    file_format: str | None = None
    camera_model_include: list[str] | None = None
    camera_model_exclude: list[str] | None = None
    lens_model_include: list[str] | None = None
    lens_model_exclude: list[str] | None = None
    file_format_include: list[str] | None = None
    file_format_exclude: list[str] | None = None
    shot_year_include: list[str] | None = None
    shot_year_exclude: list[str] | None = None
    shot_month_include: list[str] | None = None
    shot_month_exclude: list[str] | None = None
    shot_day_include: list[str] | None = None
    shot_day_exclude: list[str] | None = None
    is_raw: bool | None = None
    scan_status: str | None = None
    root_id: str | None = None
    folder_path: str | None = None

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> AssetFilterQuery:
        """Project a mapping onto the stable filter contract, ignoring unrelated keys."""
        return cls(**{query_field.name: values.get(query_field.name) for query_field in fields(cls)})

    def to_mapping(self) -> dict[str, Any]:
        return {query_field.name: getattr(self, query_field.name) for query_field in fields(self)}


@dataclass(frozen=True, slots=True)
class AssetListQuery:
    filters: AssetFilterQuery = field(default_factory=AssetFilterQuery)
    saved_view_id: str | None = None
    quick_view_id: str | None = None
    sort_by: str = "updated_at"
    sort_dir: str = "desc"
    page: int = 1
    page_size: int = 60
    cursor: str | None = None

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> AssetListQuery:
        """Build the listing query from one flat transport/persistence mapping."""
        return cls(
            filters=AssetFilterQuery.from_mapping(values),
            saved_view_id=values.get("saved_view_id"),
            quick_view_id=values.get("quick_view_id"),
            sort_by=values.get("sort_by") or "updated_at",
            sort_dir=values.get("sort_dir") or "desc",
            page=1 if values.get("page") is None else values["page"],
            page_size=60 if values.get("page_size") is None else values["page_size"],
            cursor=values.get("cursor"),
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            **self.filters.to_mapping(),
            "saved_view_id": self.saved_view_id,
            "quick_view_id": self.quick_view_id,
            "sort_by": self.sort_by,
            "sort_dir": self.sort_dir,
            "page": self.page,
            "page_size": self.page_size,
            "cursor": self.cursor,
        }


def build_asset_filter_scope(filters: AssetFilterQuery) -> AssetListingScope:
    clauses: list[str] = ["r.status='active'", *non_system_asset_clauses("a")]
    params: list[Any] = []
    joins = ""
    if filters.root_id:
        clauses.append("a.root_id=?")
        params.append(filters.root_id)
    normalized_folder = normalize_folder_path(filters.folder_path)
    if normalized_folder:
        folder_clause, folder_values = folder_range_condition("a.relative_path", normalized_folder)
        clauses.append(folder_clause)
        params.extend(folder_values)
    if filters.query:
        clauses.append("a.relative_path LIKE ?")
        params.append(f"%{filters.query}%")
    if filters.media_type:
        clauses.append("a.media_type=?")
        params.append(filters.media_type)
    normalized_media_types = normalize_media_types(filters.media_types)
    if normalized_media_types:
        placeholders = ",".join("?" for _ in normalized_media_types)
        clauses.append(f"a.media_type IN ({placeholders})")
        params.extend(normalized_media_types)
    if filters.camera_make:
        clauses.append("a.camera_make=?")
        params.append(filters.camera_make)
    if filters.camera_model:
        clauses.append("a.camera_model=?")
        params.append(filters.camera_model)
    if filters.lens_model:
        clauses.append("a.lens_model=?")
        params.append(filters.lens_model)
    if filters.shot_from:
        clauses.append("a.shot_at>=?")
        params.append(filters.shot_from)
    if filters.shot_to:
        clauses.append("a.shot_at<=?")
        params.append(filters.shot_to)
    if filters.file_format:
        clauses.append("a.file_format=?")
        params.append(filters.file_format.lower().lstrip("."))
    add_multivalue_filter(clauses, params, "a.camera_model", filters.camera_model_include, filters.camera_model_exclude)
    add_multivalue_filter(clauses, params, "a.lens_model", filters.lens_model_include, filters.lens_model_exclude)
    add_multivalue_filter(
        clauses,
        params,
        "lower(a.file_format)",
        [value.lower().lstrip(".") for value in (filters.file_format_include or [])],
        [value.lower().lstrip(".") for value in (filters.file_format_exclude or [])],
    )
    add_multivalue_filter(clauses, params, "a.shot_year", filters.shot_year_include, filters.shot_year_exclude)
    add_multivalue_filter(clauses, params, "a.shot_month", filters.shot_month_include, filters.shot_month_exclude)
    add_multivalue_filter(clauses, params, "a.shot_day", filters.shot_day_include, filters.shot_day_exclude)
    if filters.is_raw is not None:
        raw_formats = [extension.lstrip(".") for extension in sorted(RAW_EXTENSIONS)]
        placeholders = ",".join("?" for _value in raw_formats)
        if filters.is_raw:
            clauses.append(f"a.file_format IN ({placeholders})")
        else:
            clauses.append(f"a.file_format NOT IN ({placeholders})")
        params.extend(raw_formats)
    if filters.scan_status:
        clauses.append("a.scan_status=?")
        params.append(filters.scan_status)
    if filters.tag:
        joins = "JOIN asset_tags t ON t.asset_id = a.asset_id"
        clauses.append("t.tag=?")
        params.append(filters.tag)
    return {"clauses": clauses, "params": params, "joins": joins, "normalized_media_types": normalized_media_types}
