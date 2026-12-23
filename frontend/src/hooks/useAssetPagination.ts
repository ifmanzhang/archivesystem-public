import { useRef, type Dispatch, type SetStateAction } from "react";
import { assetsApi } from "../api";
import type { Asset } from "../types";
import { assetItemKey, sortAssets, type SortBy, type SortDir } from "../utils/gallery";
import type { FolderSelection, ViewMode } from "./useWorkspaceNavigation";

type AssetQueryParams = Parameters<typeof assetsApi.assets>[0];

type UseAssetPaginationOptions = {
  assets: Asset[];
  totalAssets: number;
  viewMode: ViewMode;
  isMediaWorkspace: boolean;
  selectedFolders: FolderSelection[];
  sortBy: SortBy;
  sortDir: SortDir;
  getAssetParams: (page: number, scope?: FolderSelection) => AssetQueryParams;
  setAssets: Dispatch<SetStateAction<Asset[]>>;
  setTotalAssets: (total: number) => void;
  setError: (message: string) => void;
};

export function useAssetPagination({
  assets,
  totalAssets,
  viewMode,
  isMediaWorkspace,
  selectedFolders,
  sortBy,
  sortDir,
  getAssetParams,
  setAssets,
  setTotalAssets,
  setError,
}: UseAssetPaginationOptions) {
  const assetPageRef = useRef(1);
  const assetCursorRef = useRef("");
  const loadMoreAssetsInFlight = useRef(false);

  function resetAssetPagination(page: number, nextCursor?: string | null) {
    assetPageRef.current = page;
    assetCursorRef.current = nextCursor || "";
  }

  async function loadMoreAssets() {
    if (viewMode === "search" || !isMediaWorkspace || loadMoreAssetsInFlight.current) return;
    if (assets.length >= totalAssets) return;
    loadMoreAssetsInFlight.current = true;
    try {
      const nextPage = assetPageRef.current + 1;
      const multiSelectScopes = selectedFolders.length > 1 ? selectedFolders : [];
      const nextPages = multiSelectScopes.length
        ? await fetchSelectedFolderAssetPages(multiSelectScopes, (scope) => assetsApi.assets(getAssetParams(nextPage, scope)))
        : [
            await assetsApi.assets({
              ...getAssetParams(nextPage),
              ...(assetCursorRef.current ? { cursor: assetCursorRef.current, page: 1 } : {}),
            }),
          ];

      setAssets((current) => {
        const seen = new Set(current.map(assetItemKey));
        const appended = nextPages.flatMap((page) => page.items).filter((asset) => !seen.has(assetItemKey(asset)));
        return sortAssets([...current, ...appended], sortBy, sortDir);
      });
      setTotalAssets(nextPages.reduce((total, page) => total + page.total, 0));
      resetAssetPagination(nextPage, multiSelectScopes.length ? "" : nextPages[0]?.next_cursor);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载更多素材失败");
    } finally {
      loadMoreAssetsInFlight.current = false;
    }
  }

  return { resetAssetPagination, loadMoreAssets };
}

async function fetchSelectedFolderAssetPages<T>(selectedFolders: FolderSelection[], fetchPage: (scope: FolderSelection) => Promise<T>) {
  const pages: T[] = [];
  for (const scope of selectedFolders) {
    pages.push(await fetchPage(scope));
  }
  return pages;
}
