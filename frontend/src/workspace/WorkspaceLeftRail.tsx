import { LeftSidebar } from "../components/LeftSidebar";
import { LibrarySidebar } from "../components/sidebar/LibrarySidebar";
import { LeftSidebarCopyPanel } from "../components/sidebar/LeftSidebarCopyPanel";
import { LeftSidebarMediaRoots } from "../components/sidebar/LeftSidebarMediaRoots";
import { LazyStorageSidebar } from "../features/storage";
import type {
  WorkspaceCopyCapability,
  WorkspaceJobsCapability,
  WorkspaceLayoutCapability,
  WorkspaceLibraryCapability,
  WorkspaceNavigationCapability,
  WorkspaceOverlaysCapability,
  WorkspaceStorageCapability,
} from "./useWorkspaceController";

type WorkspaceLeftRailProps = {
  layout: WorkspaceLayoutCapability;
  navigation: WorkspaceNavigationCapability;
  library: WorkspaceLibraryCapability;
  jobs: WorkspaceJobsCapability;
  copy: WorkspaceCopyCapability;
  storage: WorkspaceStorageCapability;
  overlays: WorkspaceOverlaysCapability;
};

export function WorkspaceLeftRail({ layout, navigation, library, jobs, copy, storage, overlays }: WorkspaceLeftRailProps) {
  const mediaProps = {
    rootPath: library.rootPath,
    setRootPath: library.setRootPath,
    chooseWindowsFolder: library.chooseWindowsFolder,
    pickingFolder: library.pickingFolder,
    addRoot: library.addRoot,
    importPlanLoading: library.importPlanLoading,
    includeJpegsOnImport: library.includeJpegsOnImport,
    setIncludeJpegsOnImport: library.setIncludeJpegsOnImport,
    rootTree: library.rootTree,
    selectedRoot: library.selectedRoot,
    selectedRootId: navigation.selectedRootId,
    selectedFolderPath: navigation.selectedFolderPath,
    selectedFolders: navigation.selectedFolders,
    directoryActionInFlight: jobs.directoryActionInFlight,
    selectFolder: navigation.selectFolder,
    toggleFolderSelection: navigation.toggleFolderSelection,
    selectFolderRange: navigation.selectFolderRange,
    backfillMetadata: jobs.backfillMetadata,
    backfillThumbnails: jobs.backfillThumbnails,
    backfillEmbeddings: jobs.backfillEmbeddings,
    processVideos: jobs.processVideos,
    processVideoStage: jobs.processVideoStage,
    setRootLocateTarget: overlays.setRootLocateTarget,
    setRelinkPath: overlays.setRelinkPath,
    setAutoUpdateChildren: overlays.setAutoUpdateChildren,
    filenameRelink: library.filenameRelink,
    hashRelink: library.hashRelink,
    setRootDeleteTarget: overlays.setRootDeleteTarget,
    showExplorerContextMenu: overlays.showExplorerContextMenu,
    videoShotSettings: jobs.videoShotSettings,
    setVideoShotSettings: jobs.setVideoShotSettings,
    relinkPath: overlays.relinkPath,
  };

  return (
    <LeftSidebar
      leftRailCollapsed={layout.leftRailCollapsed}
      setLeftRailCollapsed={layout.setLeftRailCollapsed}
      startRailResize={layout.startRailResize}
      activeJobs={jobs.activeJobs}
      cancelJob={jobs.cancelJob}
      pauseJob={jobs.pauseJob}
      resumeJob={jobs.resumeJob}
    >
      {navigation.workspaceModule === "copy" ? (
        <LeftSidebarCopyPanel
          copySourcePaths={copy.copySourcePaths}
          selectedCopyJob={copy.selectedCopyJob}
          onAddCopySource={copy.addCopySourceFolder}
          onRemoveCopySource={copy.removeCopySourcePath}
        />
      ) : navigation.workspaceModule === "library" ? (
        <LibrarySidebar
          {...mediaProps}
          selectedMediaTypes={library.selectedMediaTypes}
          toggleMediaType={library.toggleMediaType}
          chooseRelinkFolder={overlays.chooseRelinkFolder}
          relinkCandidates={library.relinkCandidates}
          acceptRelink={library.acceptRelink}
          rejectRelink={library.rejectRelink}
          tagFilter={library.tagFilter}
          setTagFilter={library.setTagFilter}
          tags={library.tags}
          collections={library.collections}
          refreshAll={library.refreshAll}
          savedViews={library.savedViews}
          quickViews={library.quickViews}
          activeListingView={library.activeListingView}
          savedViewsLoading={library.savedViewsLoading}
          applySavedView={library.applySavedView}
          applyQuickView={library.applyQuickView}
          clearCurrentListingView={library.clearCurrentListingView}
          renameSavedView={library.renameSavedView}
          deleteSavedView={library.deleteSavedView}
        />
      ) : navigation.workspaceModule === "import" ? (
        <LeftSidebarMediaRoots {...mediaProps} mode={navigation.mediaRootMode} />
      ) : (
        <LazyStorageSidebar
          diagnosticReport={storage.diagnosticReport}
          diagnosticSavedReport={storage.diagnosticSavedReport}
          diagnosticLoading={storage.diagnosticLoading}
          desktopStatus={storage.desktopStatus}
          onRefreshDiagnostics={storage.refreshDiagnostics}
          onDiagnosticPlan={storage.createDiagnosticPlan}
          onSaveDiagnosticReport={storage.saveDiagnosticReport}
          onOpenDiagnosticReports={storage.openDiagnosticReportsFolder}
        />
      )}
    </LeftSidebar>
  );
}
