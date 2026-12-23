import { useCallback, useEffect, useRef, useState } from "react";
import type { VideoShotSettings } from "../components/VideoImportControls";
import { useGalleryFilters, type SelectedMediaType } from "../hooks/useGalleryFilters";
import { useAssetSelection } from "../hooks/useAssetSelection";
import { useAssetSearch } from "../hooks/useAssetSearch";
import { useCopyVerify } from "../hooks/useCopyVerify";
import { useGalleryData } from "../hooks/useGalleryData";
import { useImageClusters } from "../features/image-clusters";
import { useJobs } from "../features/jobs";
import { useImageLoupeAdjustments } from "../hooks/useImageLoupeAdjustments";
import { useExplorerContextMenu } from "../hooks/useExplorerContextMenu";
import { useRelink } from "../hooks/useRelink";
import { useRootImport } from "../hooks/useRootImport";
import { useRootRemoval } from "../hooks/useRootRemoval";
import { useSavedViews } from "../hooks/useSavedViews";
import { useStorageManagement, useVideoProxyCacheWarning } from "../features/storage";
import { useToolbarState } from "../hooks/useToolbarState";
import { useVisibleAssets } from "../hooks/useVisibleAssets";
import { useWorkspaceChrome } from "../hooks/useWorkspaceChrome";
import { useWorkspaceNavigation, type CenterMode } from "../hooks/useWorkspaceNavigation";
import type { Asset, LibraryRoot, Status } from "../types";
import { useDirectoryProcessingController } from "./useDirectoryProcessingController";
import { useImageAdjustmentWorkspaceActions } from "./useImageAdjustmentWorkspaceActions";
import { useWorkspaceSavedViewController } from "./useWorkspaceSavedViewController";

const PAGE_SIZE = 120;
type LoupeReturnMode = Extract<CenterMode, "grid" | "cluster">;

type WorkspaceControllerOptions = {
  status: Status;
  setError: (value: string) => void;
};
export function useWorkspaceController({ status, setError }: WorkspaceControllerOptions) {
  const {
    query,
    setQuery,
    retentionPercent,
    setRetentionPercent,
    thumbnailColumns,
    setThumbnailColumns,
    sortBy,
    setSortBy,
    sortDir,
    setSortDir,
  } = useToolbarState();
  const [pickerOpen, setPickerOpen] = useState(false);
  const [rootDeleteTarget, setRootDeleteTarget] = useState<LibraryRoot | null>(null);
  const refreshAllRef = useRef<(options?: { forceAssets?: boolean }) => Promise<void>>(async () => {});
  const {
    viewMode,
    setViewMode,
    centerMode,
    setCenterMode,
    selectedRootId,
    setSelectedRootId,
    selectedFolderPath,
    setSelectedFolderPath,
    selectedFolders,
    setSelectedFolders,
    workspaceModule,
    setWorkspaceModule,
    importSurface,
    setImportSurface,
    librarySurface,
    setLibrarySurface,
    mediaRootMode,
    isMediaWorkspace,
    isLibraryWorkspace,
    showImportControls,
    showImageImportActions,
    showVideoImportActions,
    showLibraryTools,
    selectFolder,
    toggleFolderSelection,
    selectFolderRange,
  } = useWorkspaceNavigation();
  const storageManagement = useStorageManagement({
    active: workspaceModule === "management",
    selectedRootId,
    selectedFolderPath,
    setError,
    onCleanupExecuted: async () => refreshAllRef.current({ forceAssets: true }),
  });
  const refreshStorageSummary = storageManagement.refreshStorageSummary;
  const executeCleanupPlan = storageManagement.executeCleanupPlan;
  const copyVerify = useCopyVerify({ active: workspaceModule === "copy", setError });
  const {
    leftRailCollapsed,
    setLeftRailCollapsed,
    rightRailCollapsed,
    setRightRailCollapsed,
    filmstripCollapsed,
    setFilmstripCollapsed,
    filterBarCollapsed,
    setFilterBarCollapsed,
    leftRailWidth,
    rightRailWidth,
    filmstripHeight,
    startRailResize,
    startFilmstripResize,
  } = useWorkspaceChrome();
  const { explorerContextMenu, setExplorerContextMenu, showExplorerContextMenu, openContextTargetInExplorer } = useExplorerContextMenu(setError);
  const [videoShotSettings, setVideoShotSettings] = useState<VideoShotSettings>({
    shot_detector: "content",
    sample_interval_seconds: 1,
    min_segment_seconds: 30,
    target_segment_seconds: 60,
    max_segment_seconds: 90,
    keyframes_per_segment: 1,
  });
  const {
    selectedMediaTypes,
    effectiveMediaTypes,
    effectiveMediaTypesKey,
    tagFilter,
    setTagFilter,
    cameraModelFilter,
    setCameraModelFilter,
    lensModelFilter,
    setLensModelFilter,
    fileFormatFilter,
    setFileFormatFilter,
    shotYearFilter,
    setShotYearFilter,
    shotMonthFilter,
    setShotMonthFilter,
    shotDayFilter,
    setShotDayFilter,
    metadataFilterKey,
    clearFilters,
    toggleMediaTypeFilter,
  } = useGalleryFilters(workspaceModule, importSurface);
  const savedViews = useSavedViews({
    active: !!status?.unlocked && isLibraryWorkspace,
    setError,
  });
  const {
    jobs,
    activeJobs,
    scopedActiveJobs,
    hasProgressJobs,
    refreshJobsOnly,
    triggerJobRefresh,
    cancelJob,
    pauseJob,
    resumeJob,
  } = useJobs({
    unlocked: !!status?.unlocked,
    selectedRootId,
    onCompletionRefresh: async () => {
      await refreshAllRef.current({ forceAssets: true });
    },
    onError: setError,
  });
  const videoProxyCacheWarning = useVideoProxyCacheWarning({
    unlocked: !!status?.unlocked,
    jobs,
    onOpenStorage: () => {
      setWorkspaceModule("management");
      void refreshStorageSummary();
    },
  });
  const refreshStorageSummaryWithProxyWarning = useCallback(async () => {
    await refreshStorageSummary();
    await videoProxyCacheWarning.checkNow("storage-refresh");
  }, [refreshStorageSummary, videoProxyCacheWarning]);
  const executeCleanupPlanWithProxyWarning = useCallback(async () => {
    await executeCleanupPlan();
    await videoProxyCacheWarning.checkNow("storage-cleanup");
  }, [executeCleanupPlan, videoProxyCacheWarning]);
  const {
    rootLocateTarget,
    setRootLocateTarget,
    relinkCandidates,
    setRelinkCandidates,
    relinkPath,
    setRelinkPath,
    autoUpdateChildren,
    setAutoUpdateChildren,
    locateRoot,
    chooseRelinkFolder,
    filenameRelink,
    hashRelink,
    acceptRelink,
    rejectRelink,
  } = useRelink({
    selectedRootId,
    setError,
    refreshAll: async (options) => refreshAllRef.current(options),
  });

  const {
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
    assetQueryParams,
    thumbnailReloadToken,
    setThumbnailReloadToken,
    refreshAll,
    loadMoreAssets,
  } = useGalleryData({
    unlocked: !!status?.unlocked,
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
    savedViewId: savedViews.savedViewId,
    quickViewId: savedViews.quickViewId,
    sortBy,
    sortDir,
    viewMode,
    pageSize: PAGE_SIZE,
    setRelinkCandidates,
    setError,
  });
  refreshAllRef.current = refreshAll;

  const importControls = useRootImport({
    workspaceModule,
    importSurface,
    effectiveMediaTypes,
    setError,
    setPickerOpen,
    refreshJobsOnly,
    setRootTree,
    setSelectedRootId,
    setSelectedFolderPath,
    setSelectedFolders,
    setViewMode,
    setCenterMode,
  });

  const roots = rootTree as LibraryRoot[];
  const selectedRoot = roots.find((root) => root.root_id === selectedRootId);
  const selectedDirectoryTargets = selectedFolders.length ? selectedFolders : selectedRootId ? [{ root_id: selectedRootId, folder_path: selectedFolderPath }] : [];
  const { searchBusy, textSearch, similarSearch } = useAssetSearch({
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
    refreshBrowse: async () => refreshAll({ forceAssets: true }),
  });

  useEffect(() => {
    setCenterMode("grid");
  }, [selectedMediaTypes, tagFilter, metadataFilterKey, selectedRootId, selectedFolderPath]);

  function toggleMediaType(mediaType: SelectedMediaType) {
    toggleMediaTypeFilter(mediaType);
    setViewMode("browse");
    setCenterMode("grid");
  }

  const visibleAssets = useVisibleAssets({ assets, retentionPercent, sortBy, sortDir, viewMode });
  const imageClusters = useImageClusters({
    isLibraryWorkspace,
    selectedRootId,
    selectedFolderPath,
    viewMode,
    visibleAssets,
    totalAssets,
    assetQueryParams,
    setCenterMode,
    setError,
    triggerJobRefresh,
  });
  const {
    directoryActionInFlight,
    backfillMetadata,
    backfillThumbnails,
    backfillEmbeddings,
    processVideos,
    processVideoStage,
  } = useDirectoryProcessingController({
    visibleAssets,
    videoShotSettings,
    selectedDirectoryTargets,
    triggerJobRefresh,
    refreshJobsOnly,
    setThumbnailReloadToken,
    setError,
  });
  const { selected, setSelected, selectAsset, openLoupe, moveLoupe } = useAssetSelection({
    visibleAssets,
    setCenterMode,
    setError,
  });
  const loupeReturnModeRef = useRef<LoupeReturnMode>("grid");
  const openLoupeFromGrid = useCallback(
    (asset: Asset) => {
      loupeReturnModeRef.current = "grid";
      openLoupe(asset);
    },
    [openLoupe],
  );
  const openClusterAsset = useCallback(
    (asset: Asset) => {
      loupeReturnModeRef.current = "cluster";
      openLoupe(asset);
    },
    [openLoupe],
  );
  const closeLoupe = useCallback(() => {
    setCenterMode(loupeReturnModeRef.current === "cluster" && imageClusters.clusterResult ? "cluster" : "grid");
    loupeReturnModeRef.current = "grid";
  }, [imageClusters.clusterResult, setCenterMode]);
  const imageLoupe = useImageLoupeAdjustments(selected, centerMode === "loupe" && selected?.media_type === "image");
  const imageAdjustmentActions = useImageAdjustmentWorkspaceActions({
    selected,
    visibleAssets,
    imageLoupe,
    setThumbnailReloadToken,
    setError,
  });
  const { removeRoot, removeRootAfterCleanup } = useRootRemoval({
    selectedRootId,
    selected,
    setSelectedRootId,
    setSelectedFolderPath,
    setSelectedFolders,
    setSelected,
    setCenterMode,
    setRootDeleteTarget,
    setError,
    refreshAll,
  });

  const listingViews = useWorkspaceSavedViewController({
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
    selectedDirectoryCount: selectedDirectoryTargets.length,
    setSelectedFolders,
    sortBy,
    sortDir,
    pageSize: PAGE_SIZE,
    setViewMode,
    setCenterMode,
    setError,
  });
  const currentLocationTitle = listingViews.currentLocationTitle;
  const libraryCount = viewMode === "search" ? visibleAssets.length : totalAssets;

  const layout = {
    leftRailCollapsed,
    setLeftRailCollapsed,
    rightRailCollapsed,
    setRightRailCollapsed,
    filmstripCollapsed,
    setFilmstripCollapsed,
    filterBarCollapsed,
    setFilterBarCollapsed,
    leftRailWidth,
    rightRailWidth,
    filmstripHeight,
    startRailResize,
    startFilmstripResize,
  };
  const navigation = {
    workspaceModule,
    setWorkspaceModule,
    isMediaWorkspace,
    isLibraryWorkspace,
    showImportControls,
    showImageImportActions,
    showVideoImportActions,
    showLibraryTools,
    selectedRootId,
    setSelectedRootId,
    selectedFolderPath,
    setSelectedFolderPath,
    selectedFolders,
    setSelectedFolders,
    selectFolder,
    toggleFolderSelection,
    selectFolderRange,
    importSurface,
    setImportSurface,
    librarySurface,
    setLibrarySurface,
    mediaRootMode,
    centerMode,
    setCenterMode,
    viewMode,
  };
  const library = {
    ...importControls,
    rootTree,
    roots,
    selectedRoot,
    selectedMediaTypes,
    toggleMediaType,
    tagFilter,
    setTagFilter,
    tags,
    collections,
    refreshAll,
    savedViews: savedViews.savedViews,
    quickViews: savedViews.quickViews,
    activeListingView: savedViews.activeView,
    activeListingViewLabel: savedViews.activeViewLabel,
    savedViewsLoading: savedViews.savedViewsLoading,
    applySavedView: listingViews.applySavedView,
    applyQuickView: listingViews.applyQuickView,
    clearCurrentListingView: listingViews.clearCurrentListingView,
    saveCurrentListingView: listingViews.saveCurrentListingView,
    renameSavedView: savedViews.renameSavedView,
    deleteSavedView: savedViews.deleteSavedView,
    currentLocationTitle,
    libraryCount,
    query,
    setQuery,
    textSearch,
    searchBusy,
    retentionPercent,
    setRetentionPercent,
    thumbnailColumns,
    setThumbnailColumns,
    showAdjustedThumbnails: imageAdjustmentActions.showAdjustedThumbnails,
    sortBy,
    setSortBy,
    sortDir,
    setSortDir,
    facets,
    cameraModelFilter,
    setCameraModelFilter,
    lensModelFilter,
    setLensModelFilter,
    fileFormatFilter,
    setFileFormatFilter,
    shotYearFilter,
    setShotYearFilter,
    shotMonthFilter,
    setShotMonthFilter,
    shotDayFilter,
    setShotDayFilter,
    clearFilters,
    visibleAssets,
    totalAssets,
    selected,
    imageLoupe,
    imageAdjustmentCopyTargetCount: imageAdjustmentActions.imageAdjustmentCopyTargetCount,
    copyImageAdjustmentsToVisible: imageAdjustmentActions.copyImageAdjustmentsToVisible,
    setSelected,
    selectAsset,
    openLoupe: openLoupeFromGrid,
    openClusterAsset,
    closeLoupe,
    moveLoupe,
    similarSearch,
    loadMoreAssets,
    thumbnailCoverage,
    coverage,
    metadataCoverage,
    thumbnailReloadToken,
    relinkCandidates,
    filenameRelink,
    hashRelink,
    acceptRelink,
    rejectRelink,
  };
  const jobsCapability = {
    directoryActionInFlight,
    backfillMetadata,
    backfillThumbnails,
    backfillEmbeddings,
    processVideos,
    processVideoStage,
    videoShotSettings,
    setVideoShotSettings,
    activeJobs,
    scopedActiveJobs,
    cancelJob,
    pauseJob,
    resumeJob,
  };
  const storage = {
    ...storageManagement,
    refreshStorageSummary: refreshStorageSummaryWithProxyWarning,
    executeCleanupPlan: executeCleanupPlanWithProxyWarning,
  };
  const overlays = {
    pickerOpen,
    setPickerOpen,
    rootDeleteTarget,
    setRootDeleteTarget,
    removeRoot,
    removeRootAfterCleanup,
    rootLocateTarget,
    setRootLocateTarget,
    locateRoot,
    relinkPath,
    setRelinkPath,
    autoUpdateChildren,
    setAutoUpdateChildren,
    chooseRelinkFolder,
    explorerContextMenu,
    setExplorerContextMenu,
    showExplorerContextMenu,
    openContextTargetInExplorer,
    videoProxyCacheWarning,
  };

  return {
    layout,
    navigation,
    library,
    jobs: jobsCapability,
    clusters: imageClusters,
    storage,
    copy: copyVerify,
    overlays,
  };
}

export type WorkspaceController = ReturnType<typeof useWorkspaceController>;
export type WorkspaceLayoutCapability = WorkspaceController["layout"];
export type WorkspaceNavigationCapability = WorkspaceController["navigation"];
export type WorkspaceLibraryCapability = WorkspaceController["library"];
export type WorkspaceJobsCapability = WorkspaceController["jobs"];
export type WorkspaceClustersCapability = WorkspaceController["clusters"];
export type WorkspaceStorageCapability = WorkspaceController["storage"];
export type WorkspaceCopyCapability = WorkspaceController["copy"];
export type WorkspaceOverlaysCapability = WorkspaceController["overlays"];
