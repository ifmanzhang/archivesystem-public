import { useEffect, useRef, useState } from "react";
import { assetsApi, rootsApi, searchApi } from "../api";
import type { AssetQueryParams, CoverageQueryParams } from "../api/assets";
import type {
  Asset,
  CollectionInfo,
  EmbeddingCoverage,
  LibraryRootTree,
  MetadataCoverage,
  MetadataFacets,
  TagInfo,
  ThumbnailCoverage,
} from "../types";
import { assetItemKey, sortAssets, type SortBy, type SortDir } from "../utils/gallery";
import { useAssetPagination } from "./useAssetPagination";
import { useAssetQueryParams } from "./useAssetQueryParams";
import { useCoverageVerification } from "./useCoverageVerification";
import type { FacetFilter, MediaWorkspaceModule, SelectedMediaType } from "./useGalleryFilters";
import type { FolderSelection, ViewMode } from "./useWorkspaceNavigation";

type RefreshOptions = { forceAssets?: boolean };

type UseGalleryDataOptions = {
  unlocked: boolean;
  workspaceModule: MediaWorkspaceModule;
  isMediaWorkspace: boolean;
  isLibraryWorkspace: boolean;
  hasProgressJobs: boolean;
  selectedMediaTypes: SelectedMediaType[];
  effectiveMediaTypes: SelectedMediaType[];
  effectiveMediaTypesKey: string;
  tagFilter: string;
  cameraModelFilter: FacetFilter;
  lensModelFilter: FacetFilter;
  fileFormatFilter: FacetFilter;
  shotYearFilter: FacetFilter;
  shotMonthFilter: FacetFilter;
  shotDayFilter: FacetFilter;
  metadataFilterKey: string;
  selectedRootId: string;
  selectedFolderPath: string;
  selectedFolders: FolderSelection[];
  savedViewId?: string;
  quickViewId?: string;
  sortBy: SortBy;
  sortDir: SortDir;
  viewMode: ViewMode;
  pageSize: number;
  setRelinkCandidates: (candidates: Awaited<ReturnType<typeof rootsApi.relinkCandidates>>) => void;
  setError: (message: string) => void;
};

export function useGalleryData({
  unlocked,
  workspaceModule,
  isMediaWorkspace,
  isLibraryWorkspace,
  hasProgressJobs,
  selectedMediaTypes,
  effectiveMediaTypes,
  effectiveMediaTypesKey,
  tagFilter,
  cameraModelFilter,
  lensModelFilter,
  fileFormatFilter,
  shotYearFilter,
  shotMonthFilter,
  shotDayFilter,
  metadataFilterKey,
  selectedRootId,
  selectedFolderPath,
  selectedFolders,
  savedViewId,
  quickViewId,
  sortBy,
  sortDir,
  viewMode,
  pageSize,
  setRelinkCandidates,
  setError,
}: UseGalleryDataOptions) {
  const [rootTree, setRootTree] = useState<LibraryRootTree[]>([]);
  const [assets, setAssets] = useState<Asset[]>([]);
  const [totalAssets, setTotalAssets] = useState(0);
  const [tags, setTags] = useState<TagInfo[]>([]);
  const [collections, setCollections] = useState<CollectionInfo[]>([]);
  const [facets, setFacets] = useState<MetadataFacets | null>(null);
  const [coverage, setCoverage] = useState<EmbeddingCoverage | null>(null);
  const [thumbnailCoverage, setThumbnailCoverage] = useState<ThumbnailCoverage | null>(null);
  const [metadataCoverage, setMetadataCoverage] = useState<MetadataCoverage | null>(null);
  const [coverageVerifying, setCoverageVerifying] = useState(false);
  const [coverageVerifyToken, setCoverageVerifyToken] = useState(0);
  const [thumbnailReloadToken, setThumbnailReloadToken] = useState(0);

  const thumbnailCoverageKey = useRef("");
  const refreshAllInFlight = useRef(false);
  const refreshStaticKey = useRef("");
  const refreshFacetKey = useRef("");
  const refreshCoverageKey = useRef("");

  const assetQueryParams = useAssetQueryParams({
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
  });

  const { resetAssetPagination, loadMoreAssets } = useAssetPagination({
    assets,
    totalAssets,
    viewMode,
    isMediaWorkspace,
    selectedFolders,
    sortBy,
    sortDir,
    getAssetParams: assetQueryParams,
    setAssets,
    setTotalAssets,
    setError,
  });

  async function refreshAll(options: RefreshOptions = {}) {
    if (refreshAllInFlight.current) return;
    refreshAllInFlight.current = true;
    setError("");
    try {
      const shouldUpdateAssets = options.forceAssets ?? (viewMode !== "search" || !isLibraryWorkspace);
      const staticKey = `${workspaceModule}|${effectiveMediaTypesKey}`;
      const selectedFoldersKey = selectedFolders.map((selection) => `${selection.root_id}:${selection.folder_path}`).join("|");
      const viewKey = `${savedViewId || ""}|${quickViewId || ""}`;
      const facetKey = `${selectedRootId}|${selectedFolderPath}|${selectedFoldersKey}|${effectiveMediaTypesKey}|${viewKey}`;
      const coverageFilterKey = `${tagFilter}|${metadataFilterKey}`;
      const coverageKey = `${facetKey}|${coverageFilterKey}|${coverageVerifyToken}`;
      const shouldUpdateStatic = options.forceAssets || refreshStaticKey.current !== staticKey;
      const shouldUpdateFacets = options.forceAssets || refreshFacetKey.current !== facetKey;
      const shouldUpdateCoverage = options.forceAssets || refreshCoverageKey.current !== coverageKey;
      const coverageParams = selectedFolders.length > 1 ? null : coverageQueryParams(assetQueryParams(1));
      const [
        nextRoots,
        nextAssets,
        nextTags,
        nextCollections,
        nextFacets,
        nextCoverage,
        nextThumbnailCoverage,
        nextMetadataCoverage,
      ] = await Promise.all([
        shouldUpdateStatic ? rootsApi.rootTree(effectiveMediaTypes) : Promise.resolve(rootTree),
        shouldUpdateAssets
          ? selectedFolders.length > 1
            ? fetchSelectedFolderAssetPages(selectedFolders, (scope) => assetsApi.assets(assetQueryParams(1, scope)))
            : assetsApi.assets(assetQueryParams(1))
          : Promise.resolve(null),
        shouldUpdateStatic && isLibraryWorkspace ? searchApi.tags() : Promise.resolve(tags),
        shouldUpdateStatic && isLibraryWorkspace ? searchApi.collections() : Promise.resolve(collections),
        shouldUpdateFacets ? assetsApi.metadataFacets({ root_id: selectedRootId, folder_path: selectedFolderPath, media_types: effectiveMediaTypes }) : Promise.resolve(facets),
        shouldUpdateCoverage
          ? selectedFolders.length > 1
            ? fetchSelectedFolderCoverage(selectedFolders, (scope) => assetsApi.embeddingCoverage(coverageQueryParams(assetQueryParams(1, scope))))
            : assetsApi.embeddingCoverage(coverageParams ?? {})
          : Promise.resolve(coverage),
        shouldUpdateCoverage
          ? selectedFolders.length > 1
            ? fetchSelectedFolderThumbnailCoverage(selectedFolders, (scope) => assetsApi.thumbnailCoverage(coverageQueryParams(assetQueryParams(1, scope))))
            : assetsApi.thumbnailCoverage(coverageParams ?? {})
          : Promise.resolve(thumbnailCoverage),
        shouldUpdateCoverage
          ? selectedFolders.length > 1
            ? fetchSelectedFolderMetadataCoverage(selectedFolders, (scope) => assetsApi.metadataCoverage(coverageQueryParams(assetQueryParams(1, scope))))
            : assetsApi.metadataCoverage(coverageParams ?? {})
          : Promise.resolve(metadataCoverage),
      ]);
      setRootTree(nextRoots);
      if (nextAssets) {
        const pages = Array.isArray(nextAssets) ? nextAssets : [nextAssets];
        const seen = new Set<string>();
        const mergedItems = pages
          .flatMap((page) => page.items)
          .filter((asset) => {
            const key = assetItemKey(asset);
            if (seen.has(key)) return false;
            seen.add(key);
            return true;
          });
        setAssets(sortAssets(mergedItems, sortBy, sortDir));
        setTotalAssets(pages.reduce((total, page) => total + page.total, 0));
        resetAssetPagination(1, selectedFolders.length > 1 ? "" : pages[0]?.next_cursor);
      }
      if (isLibraryWorkspace) {
        setTags(nextTags);
        setCollections(nextCollections);
      }
      if (shouldUpdateStatic) refreshStaticKey.current = staticKey;
      if (shouldUpdateFacets) refreshFacetKey.current = facetKey;
      if (shouldUpdateCoverage) refreshCoverageKey.current = coverageKey;
      setFacets(nextFacets);
      if (nextCoverage) setCoverage(nextCoverage);
      if (nextThumbnailCoverage) {
        setThumbnailCoverage(nextThumbnailCoverage);
        const nextThumbnailCoverageKey = `${nextThumbnailCoverage.generated_images}/${nextThumbnailCoverage.total_images}/${nextThumbnailCoverage.missing_images}`;
        if (thumbnailCoverageKey.current && thumbnailCoverageKey.current !== nextThumbnailCoverageKey) {
          setThumbnailReloadToken(Date.now());
        }
        thumbnailCoverageKey.current = nextThumbnailCoverageKey;
      }
      if (nextMetadataCoverage) setMetadataCoverage(nextMetadataCoverage);
      if (selectedRootId && isLibraryWorkspace) {
        setRelinkCandidates(await rootsApi.relinkCandidates(selectedRootId));
      } else if (!isLibraryWorkspace) {
        setRelinkCandidates([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "刷新失败");
    } finally {
      refreshAllInFlight.current = false;
    }
  }

  useEffect(() => {
    if (hasProgressJobs) return;
    refreshAll();
  }, [
    hasProgressJobs,
    workspaceModule,
    selectedMediaTypes,
    tagFilter,
    metadataFilterKey,
    selectedRootId,
    selectedFolderPath,
    selectedFolders,
    savedViewId,
    quickViewId,
    sortBy,
    sortDir,
    viewMode,
  ]);

  useCoverageVerification({
    unlocked,
    hasProgressJobs,
    isMediaWorkspace,
    coverageScopes:
      selectedFolders.length > 1
        ? selectedFolders.map((scope) => coverageQueryParams(assetQueryParams(1, scope)))
        : [coverageQueryParams(assetQueryParams(1))],
    coverageScopeKey: [
      selectedRootId,
      selectedFolderPath,
      selectedFolders.map((selection) => `${selection.root_id}:${selection.folder_path}`).join("|"),
      effectiveMediaTypesKey,
      tagFilter,
      metadataFilterKey,
    ].join("|"),
    coverageVerifyToken,
    thumbnailCoverageKey,
    setCoverage,
    setThumbnailCoverage,
    setThumbnailReloadToken,
    setCoverageVerifying,
    setError,
  });

  return {
    rootTree,
    setRootTree,
    assets,
    setAssets,
    totalAssets,
    setTotalAssets,
    tags,
    collections,
    facets,
    coverage,
    thumbnailCoverage,
    metadataCoverage,
    coverageVerifying,
    coverageVerifyToken,
    setCoverageVerifyToken,
    thumbnailReloadToken,
    setThumbnailReloadToken,
    assetQueryParams,
    refreshAll,
    loadMoreAssets,
  };
}

async function fetchSelectedFolderAssetPages<T>(selectedFolders: FolderSelection[], fetchPage: (scope: FolderSelection) => Promise<T>) {
  const pages: T[] = [];
  for (const scope of selectedFolders) {
    pages.push(await fetchPage(scope));
  }
  return pages;
}

function coverageQueryParams(params: AssetQueryParams): CoverageQueryParams {
  return {
    media_types: params.media_types,
    tag: params.tag,
    camera_model_include: params.camera_model_include,
    camera_model_exclude: params.camera_model_exclude,
    lens_model_include: params.lens_model_include,
    lens_model_exclude: params.lens_model_exclude,
    file_format_include: params.file_format_include,
    file_format_exclude: params.file_format_exclude,
    shot_year_include: params.shot_year_include,
    shot_year_exclude: params.shot_year_exclude,
    shot_month_include: params.shot_month_include,
    shot_month_exclude: params.shot_month_exclude,
    shot_day_include: params.shot_day_include,
    shot_day_exclude: params.shot_day_exclude,
    root_id: params.root_id,
    folder_path: params.folder_path,
  };
}

async function fetchSelectedFolderCoverage(
  selectedFolders: FolderSelection[],
  fetchCoverage: (scope: FolderSelection) => Promise<EmbeddingCoverage>,
): Promise<EmbeddingCoverage> {
  const coverages = await fetchSelectedFolderAssetPages(selectedFolders, fetchCoverage);
  return coverages.reduce<EmbeddingCoverage>(
    (total, item) => ({
      model_id: total.model_id || item.model_id,
      qdrant_collection: total.qdrant_collection || item.qdrant_collection,
      indexed_images: total.indexed_images + item.indexed_images,
      total_images: total.total_images + item.total_images,
      missing_images: total.missing_images + item.missing_images,
    }),
    { model_id: "", qdrant_collection: "", indexed_images: 0, total_images: 0, missing_images: 0 },
  );
}

async function fetchSelectedFolderThumbnailCoverage(
  selectedFolders: FolderSelection[],
  fetchCoverage: (scope: FolderSelection) => Promise<ThumbnailCoverage>,
): Promise<ThumbnailCoverage> {
  const coverages = await fetchSelectedFolderAssetPages(selectedFolders, fetchCoverage);
  return coverages.reduce<ThumbnailCoverage>(
    (total, item) => ({
      generated_images: total.generated_images + item.generated_images,
      total_images: total.total_images + item.total_images,
      missing_images: total.missing_images + item.missing_images,
      coverage_source: total.coverage_source === "verified" && item.coverage_source === "verified" ? "verified" : "sqlite",
      verified_at: total.verified_at && item.verified_at ? total.verified_at : null,
    }),
    { generated_images: 0, total_images: 0, missing_images: 0, coverage_source: "verified", verified_at: null },
  );
}

async function fetchSelectedFolderMetadataCoverage(
  selectedFolders: FolderSelection[],
  fetchCoverage: (scope: FolderSelection) => Promise<MetadataCoverage>,
): Promise<MetadataCoverage> {
  const coverages = await fetchSelectedFolderAssetPages(selectedFolders, fetchCoverage);
  return coverages.reduce<MetadataCoverage>(
    (total, item) => ({
      read_images: total.read_images + item.read_images,
      total_images: total.total_images + item.total_images,
      missing_images: total.missing_images + item.missing_images,
      coverage_source: total.coverage_source === "verified" && item.coverage_source === "verified" ? "verified" : "sqlite",
      verified_at: total.verified_at && item.verified_at ? total.verified_at : null,
    }),
    { read_images: 0, total_images: 0, missing_images: 0, coverage_source: "verified", verified_at: null },
  );
}
