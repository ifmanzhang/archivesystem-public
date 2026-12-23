import { assetsApi } from "../api";
import type { FacetFilter, SelectedMediaType } from "./useGalleryFilters";
import type { FolderSelection } from "./useWorkspaceNavigation";
import type { SortBy, SortDir } from "../utils/gallery";

type AssetQueryParams = Parameters<typeof assetsApi.assets>[0];

type UseAssetQueryParamsOptions = {
  effectiveMediaTypes: SelectedMediaType[];
  tagFilter: string;
  cameraModelFilter: FacetFilter;
  lensModelFilter: FacetFilter;
  fileFormatFilter: FacetFilter;
  shotYearFilter: FacetFilter;
  shotMonthFilter: FacetFilter;
  shotDayFilter: FacetFilter;
  selectedRootId: string;
  selectedFolderPath: string;
  savedViewId?: string;
  quickViewId?: string;
  sortBy: SortBy;
  sortDir: SortDir;
  pageSize: number;
};

export function useAssetQueryParams({
  effectiveMediaTypes,
  tagFilter,
  cameraModelFilter,
  lensModelFilter,
  fileFormatFilter,
  shotYearFilter,
  shotMonthFilter,
  shotDayFilter,
  selectedRootId,
  selectedFolderPath,
  savedViewId,
  quickViewId,
  sortBy,
  sortDir,
  pageSize,
}: UseAssetQueryParamsOptions) {
  return function assetQueryParams(page = 1, scope?: FolderSelection): AssetQueryParams {
    return {
      media_types: effectiveMediaTypes,
      tag: tagFilter,
      camera_model_include: cameraModelFilter.include,
      camera_model_exclude: cameraModelFilter.exclude,
      lens_model_include: lensModelFilter.include,
      lens_model_exclude: lensModelFilter.exclude,
      file_format_include: fileFormatFilter.include,
      file_format_exclude: fileFormatFilter.exclude,
      shot_year_include: shotYearFilter.include,
      shot_year_exclude: shotYearFilter.exclude,
      shot_month_include: shotMonthFilter.include,
      shot_month_exclude: shotMonthFilter.exclude,
      shot_day_include: shotDayFilter.include,
      shot_day_exclude: shotDayFilter.exclude,
      root_id: scope?.root_id ?? selectedRootId,
      folder_path: scope?.folder_path ?? selectedFolderPath,
      saved_view_id: savedViewId || undefined,
      quick_view_id: quickViewId || undefined,
      sort_by: sortBy === "similarity" ? "updated_at" : sortBy,
      sort_dir: sortDir,
      page,
      page_size: pageSize,
      cursor: undefined,
    };
  };
}
