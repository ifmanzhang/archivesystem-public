import { useState } from "react";
import { searchApi } from "../api";
import type { Asset } from "../types";
import type { CenterMode } from "./useWorkspaceNavigation";
import type { SortBy, SortDir } from "../utils/gallery";
import { basename } from "../utils/gallery";

type ViewMode = "browse" | "search";

export function useAssetSearch({
  isLibraryWorkspace,
  query,
  setQuery,
  effectiveMediaTypes,
  selectedRootId,
  selectedFolderPath,
  setAssets,
  setTotalAssets,
  setViewMode,
  setCenterMode,
  setSortBy,
  setSortDir,
  setError,
  refreshBrowse,
}: {
  isLibraryWorkspace: boolean;
  query: string;
  setQuery: (value: string) => void;
  effectiveMediaTypes: string[];
  selectedRootId: string;
  selectedFolderPath: string;
  setAssets: (value: Asset[]) => void;
  setTotalAssets: (value: number) => void;
  setViewMode: (value: ViewMode) => void;
  setCenterMode: (value: CenterMode) => void;
  setSortBy: (value: SortBy) => void;
  setSortDir: (value: SortDir) => void;
  setError: (value: string) => void;
  refreshBrowse: () => Promise<void>;
}) {
  const [searchBusy, setSearchBusy] = useState(false);

  async function textSearch() {
    if (!isLibraryWorkspace) return;
    if (!query.trim()) {
      setViewMode("browse");
      setCenterMode("grid");
      await refreshBrowse();
      return;
    }
    if (searchBusy) return;
    setSearchBusy(true);
    setError("");
    try {
      const results = await searchApi.searchText(query.trim(), 100, 0, effectiveMediaTypes, {
        root_id: selectedRootId || undefined,
        folder_path: selectedFolderPath || undefined,
      });
      setAssets(results);
      setTotalAssets(results.length);
      setViewMode("search");
      setSortBy("similarity");
      setSortDir("desc");
      setCenterMode("grid");
    } catch (err) {
      setError(err instanceof Error ? err.message : "语义搜索失败");
    } finally {
      setSearchBusy(false);
    }
  }

  async function similarSearch(asset: Asset) {
    if (!isLibraryWorkspace) return;
    setError("");
    try {
      const results = await searchApi.searchSimilar(asset.asset_id, 100, 0, effectiveMediaTypes, {
        root_id: selectedRootId || undefined,
        folder_path: selectedFolderPath || undefined,
      });
      setAssets(results);
      setTotalAssets(results.length);
      setViewMode("search");
      setSortBy("similarity");
      setSortDir("desc");
      setCenterMode("grid");
      setQuery(`相似：${basename(asset.relative_path)}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "相似搜索失败");
    }
  }

  return {
    searchBusy,
    textSearch,
    similarSearch,
  };
}
