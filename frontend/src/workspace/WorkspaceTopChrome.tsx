import { TopBar } from "../components/TopBar";
import type {
  WorkspaceClustersCapability,
  WorkspaceLayoutCapability,
  WorkspaceLibraryCapability,
  WorkspaceNavigationCapability,
  WorkspaceStorageCapability,
} from "./useWorkspaceController";

type WorkspaceTopChromeProps = {
  layout: WorkspaceLayoutCapability;
  navigation: WorkspaceNavigationCapability;
  library: WorkspaceLibraryCapability;
  clusters: WorkspaceClustersCapability;
  storage: WorkspaceStorageCapability;
};

export function WorkspaceTopChrome({ layout, navigation, library, clusters, storage }: WorkspaceTopChromeProps) {
  const clusterDisabledReason = !navigation.selectedRootId
    ? "请先选择素材库"
    : library.selectedMediaTypes.length === 1 && library.selectedMediaTypes[0] === "video"
      ? "聚类图谱只分析图片"
      : "";
  const visibleImageCount = library.visibleAssets.filter((asset) => asset.media_type === "image").length;
  const visibleMissingVectorCount = library.visibleAssets.filter((asset) => asset.media_type === "image" && asset.embedding_status !== "indexed").length;
  const clusterVectorHint =
    visibleMissingVectorCount > 0
      ? `当前可见图片中有 ${visibleMissingVectorCount} / ${visibleImageCount} 张缺向量，聚类时会跳过。`
      : "";
  const clusterVectorHintLabel = visibleMissingVectorCount > 0 ? `缺向量 ${visibleMissingVectorCount}/${visibleImageCount}` : "";
  return (
    <TopBar
      workspaceModule={navigation.workspaceModule}
      setWorkspaceModule={navigation.setWorkspaceModule}
      importSurface={navigation.importSurface}
      setImportSurface={navigation.setImportSurface}
      librarySurface={navigation.librarySurface}
      setLibrarySurface={navigation.setLibrarySurface}
      refreshStorageSummary={storage.refreshStorageSummary}
      isMediaWorkspace={navigation.isMediaWorkspace}
      isLibraryWorkspace={navigation.isLibraryWorkspace}
      filterBarCollapsed={layout.filterBarCollapsed}
      setFilterBarCollapsed={layout.setFilterBarCollapsed}
      currentLocationTitle={library.currentLocationTitle}
      libraryCount={library.libraryCount}
      query={library.query}
      setQuery={library.setQuery}
      textSearch={library.textSearch}
      searchBusy={library.searchBusy}
      activeListingViewLabel={library.activeListingViewLabel}
      saveCurrentListingView={library.saveCurrentListingView}
      clearCurrentListingView={library.clearCurrentListingView}
      clusterBusy={clusters.clusterBusy}
      hasClusterResult={Boolean(clusters.clusterResult || clusters.clusterJob)}
      clusterDisabledReason={clusterDisabledReason}
      clusterVectorHint={clusterVectorHint}
      clusterVectorHintLabel={clusterVectorHintLabel}
      startClusterAnalysis={() => {
        void clusters.openOrStartClusterGraph();
      }}
      retentionPercent={library.retentionPercent}
      setRetentionPercent={library.setRetentionPercent}
      thumbnailColumns={library.thumbnailColumns}
      setThumbnailColumns={library.setThumbnailColumns}
      sortBy={library.sortBy}
      setSortBy={library.setSortBy}
      sortDir={library.sortDir}
      setSortDir={library.setSortDir}
      facets={library.facets}
      cameraModelFilter={library.cameraModelFilter}
      setCameraModelFilter={library.setCameraModelFilter}
      lensModelFilter={library.lensModelFilter}
      setLensModelFilter={library.setLensModelFilter}
      fileFormatFilter={library.fileFormatFilter}
      setFileFormatFilter={library.setFileFormatFilter}
      shotYearFilter={library.shotYearFilter}
      setShotYearFilter={library.setShotYearFilter}
      shotMonthFilter={library.shotMonthFilter}
      setShotMonthFilter={library.setShotMonthFilter}
      shotDayFilter={library.shotDayFilter}
      setShotDayFilter={library.setShotDayFilter}
      clearFilters={library.clearFilters}
    />
  );
}
