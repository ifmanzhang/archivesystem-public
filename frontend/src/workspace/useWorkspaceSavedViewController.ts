import type { FacetFilter, SelectedMediaType } from "../hooks/useGalleryFilters";
import type { CenterMode } from "../hooks/useWorkspaceNavigation";
import { quickViewLabel, useSavedViews } from "../hooks/useSavedViews";
import type { LibraryRoot } from "../types";
import { currentDirectoryTitle } from "../utils/gallery";

type ViewMode = "browse" | "search";
type SavedViewsController = ReturnType<typeof useSavedViews>;

type WorkspaceSavedViewControllerOptions = {
  savedViews: SavedViewsController;
  query: string;
  selectedMediaTypes: SelectedMediaType[];
  tagFilter: string;
  cameraModelFilter: FacetFilter;
  lensModelFilter: FacetFilter;
  fileFormatFilter: FacetFilter;
  shotYearFilter: FacetFilter;
  shotMonthFilter: FacetFilter;
  shotDayFilter: FacetFilter;
  selectedRoot: LibraryRoot | undefined;
  selectedRootId: string;
  setSelectedRootId: (value: string) => void;
  selectedFolderPath: string;
  setSelectedFolderPath: (value: string) => void;
  selectedDirectoryCount: number;
  setSelectedFolders: (value: Array<{ root_id: string; folder_path: string }>) => void;
  sortBy: string;
  sortDir: "asc" | "desc";
  pageSize: number;
  setViewMode: (value: ViewMode) => void;
  setCenterMode: (value: CenterMode) => void;
  setError: (value: string) => void;
};

export function useWorkspaceSavedViewController({
  savedViews,
  query,
  selectedMediaTypes,
  tagFilter,
  cameraModelFilter,
  lensModelFilter,
  fileFormatFilter,
  shotYearFilter,
  shotMonthFilter,
  shotDayFilter,
  selectedRoot,
  selectedRootId,
  setSelectedRootId,
  selectedFolderPath,
  setSelectedFolderPath,
  selectedDirectoryCount,
  setSelectedFolders,
  sortBy,
  sortDir,
  pageSize,
  setViewMode,
  setCenterMode,
  setError,
}: WorkspaceSavedViewControllerOptions) {
  const currentLocationTitle =
    savedViews.activeViewLabel ||
    (selectedDirectoryCount > 1 ? `已选 ${selectedDirectoryCount} 个目录` : currentDirectoryTitle(selectedRoot, selectedFolderPath));

  function applySavedView(view: SavedViewsController["savedViews"][number]) {
    savedViews.setActiveView({ type: "saved", id: view.saved_view_id, name: view.name });
    const queryJson = view.query_json || {};
    setSelectedRootId(typeof queryJson.root_id === "string" ? queryJson.root_id : "");
    setSelectedFolderPath(typeof queryJson.folder_path === "string" ? queryJson.folder_path : "");
    setSelectedFolders([]);
    setViewMode("browse");
    setCenterMode("grid");
  }

  function applyQuickView(view: SavedViewsController["quickViews"][number]) {
    savedViews.setActiveView({ type: "quick", id: view.quick_view_id, name: quickViewLabel(view) });
    setViewMode("browse");
    setCenterMode("grid");
  }

  function clearCurrentListingView() {
    savedViews.setActiveView(null);
    setViewMode("browse");
    setCenterMode("grid");
  }

  async function saveCurrentListingView() {
    const defaultName = query.trim() || currentDirectoryTitle(selectedRoot, selectedFolderPath) || "筛选视图";
    const name = window.prompt("保存视图名称", defaultName)?.trim();
    if (!name) return;
    try {
      await savedViews.createSavedView({
        name,
        kind: savedViews.quickViewId ? "smart_view" : "saved_search",
        query_json: cleanSavedViewQuery({
          query,
          media_types: selectedMediaTypes,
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
          root_id: selectedRootId,
          folder_path: selectedFolderPath,
          quick_view_id: savedViews.quickViewId,
          page_size: pageSize,
        }),
        sort_by: sortBy === "similarity" ? "updated_at" : sortBy,
        sort_dir: sortDir,
      });
      setViewMode("browse");
      setCenterMode("grid");
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存视图失败");
    }
  }

  return {
    currentLocationTitle,
    applySavedView,
    applyQuickView,
    clearCurrentListingView,
    saveCurrentListingView,
  };
}

function cleanSavedViewQuery(values: Record<string, unknown>) {
  return Object.fromEntries(
    Object.entries(values).filter(([, value]) => {
      if (value === null || value === undefined || value === "") return false;
      if (Array.isArray(value) && value.length === 0) return false;
      return true;
    }),
  );
}
