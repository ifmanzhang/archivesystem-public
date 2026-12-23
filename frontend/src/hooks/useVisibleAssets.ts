import { useMemo } from "react";
import type { Asset } from "../types";
import { sortAssets, type SortBy, type SortDir } from "../utils/gallery";
import type { ViewMode } from "./useWorkspaceNavigation";

type UseVisibleAssetsOptions = {
  assets: Asset[];
  retentionPercent: number;
  sortBy: SortBy;
  sortDir: SortDir;
  viewMode: ViewMode;
};

export function useVisibleAssets({
  assets,
  retentionPercent,
  sortBy,
  sortDir,
  viewMode,
}: UseVisibleAssetsOptions) {
  return useMemo(() => {
    const sorted = sortAssets(assets, sortBy, sortDir);
    if (viewMode !== "search") return sorted;
    return sorted.slice(0, Math.max(1, Math.ceil(sorted.length * (retentionPercent / 100))));
  }, [assets, retentionPercent, sortBy, sortDir, viewMode]);
}
