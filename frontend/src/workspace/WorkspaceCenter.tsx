import { CopyVerifyWorkspace } from "../components/CopyVerifyWorkspace";
import { CenterWorkspace } from "../components/LayoutPrimitives";
import { MediaWorkspaceContent } from "../components/MediaWorkspaceContent";
import { ImportPreflightPanel } from "../components/ImportPreflightPanel";
import { LazyStorageManagementWorkspace } from "../features/storage";
import type {
  WorkspaceClustersCapability,
  WorkspaceCopyCapability,
  WorkspaceJobsCapability,
  WorkspaceLayoutCapability,
  WorkspaceLibraryCapability,
  WorkspaceNavigationCapability,
  WorkspaceOverlaysCapability,
  WorkspaceStorageCapability,
} from "./useWorkspaceController";

export type WorkspaceCenterProps = {
  layout: Pick<
    WorkspaceLayoutCapability,
    | "filterBarCollapsed"
    | "filmstripCollapsed"
    | "filmstripHeight"
    | "leftRailCollapsed"
    | "leftRailWidth"
    | "rightRailCollapsed"
    | "rightRailWidth"
  >;
  navigation: Pick<
    WorkspaceNavigationCapability,
    | "centerMode"
    | "isLibraryWorkspace"
    | "isMediaWorkspace"
    | "selectedFolderPath"
    | "selectedRootId"
    | "setCenterMode"
    | "setSelectedFolderPath"
    | "setSelectedRootId"
    | "viewMode"
    | "workspaceModule"
  >;
  library: Pick<
    WorkspaceLibraryCapability,
    | "addRoot"
    | "closeLoupe"
    | "coverage"
    | "imageLoupe"
    | "importPlan"
    | "importPlanLoading"
    | "loadMoreAssets"
    | "metadataCoverage"
    | "moveLoupe"
    | "openClusterAsset"
    | "openLoupe"
    | "roots"
    | "selected"
    | "selectAsset"
    | "setUpdateChangedFiles"
    | "showAdjustedThumbnails"
    | "similarSearch"
    | "thumbnailColumns"
    | "thumbnailCoverage"
    | "thumbnailReloadToken"
    | "totalAssets"
    | "updateChangedFiles"
    | "visibleAssets"
  >;
  jobs: Pick<WorkspaceJobsCapability, "scopedActiveJobs">;
  clusters: WorkspaceClustersCapability;
  storage: Pick<
    WorkspaceStorageCapability,
    | "archivePackageLoading"
    | "archivePackagePlan"
    | "archivePackagePreflight"
    | "cleanupPlan"
    | "cleanupTypes"
    | "clearCleanupPlan"
    | "clearDiagnosticPlan"
    | "createArchivePackagePlan"
    | "createCleanupPlan"
    | "diagnosticPlan"
    | "diagnosticReport"
    | "diagnosticSelectedItemIds"
    | "executeArchivePackagePlan"
    | "executeCleanupPlan"
    | "refreshStorageSummary"
    | "runArchivePackageRestorePreflight"
    | "storageHealth"
    | "storageSummary"
    | "toggleCleanupType"
    | "toggleDiagnosticPlanItem"
  >;
  copy: Pick<
    WorkspaceCopyCapability,
    | "controlCopyJob"
    | "copyAlgorithm"
    | "copyBusy"
    | "copyDestinationPath"
    | "copyDestinationPaths"
    | "copyJobs"
    | "copySourcePath"
    | "copySourcePaths"
    | "createCopyJob"
    | "refreshCopyJobs"
    | "selectedCopyJob"
    | "selectedCopyJobId"
    | "setCopyAlgorithm"
  >;
  overlays: Pick<WorkspaceOverlaysCapability, "showExplorerContextMenu">;
  error: string;
  onError: (value: string) => void;
};

export function WorkspaceCenter({
  layout,
  navigation,
  library,
  jobs,
  clusters,
  storage,
  copy,
  overlays,
  error,
  onError,
}: WorkspaceCenterProps) {
  const loupeLayoutFitKey = [
    layout.filterBarCollapsed ? "top-collapsed" : "top-expanded",
    layout.filmstripCollapsed ? "bottom-collapsed" : `bottom-${Math.round(layout.filmstripHeight)}`,
    layout.leftRailCollapsed ? "left-collapsed" : `left-${Math.round(layout.leftRailWidth)}`,
    layout.rightRailCollapsed ? "right-collapsed" : `right-${Math.round(layout.rightRailWidth)}`,
  ].join("|");

  return (
    <CenterWorkspace
      className={[
        navigation.isMediaWorkspace ? "media-stage" : "standalone-stage",
        layout.filmstripCollapsed ? "bottom-collapsed" : "",
        layout.filterBarCollapsed ? "top-filter-collapsed" : "",
      ]
        .filter(Boolean)
        .join(" ")}
    >
      {navigation.workspaceModule === "copy" ? (
        <CopyVerifyWorkspace
          algorithm={copy.copyAlgorithm}
          setAlgorithm={copy.setCopyAlgorithm}
          sourcePath={copy.copySourcePath}
          sourcePaths={copy.copySourcePaths}
          destinationPath={copy.copyDestinationPath}
          destinationPaths={copy.copyDestinationPaths}
          copyJobs={copy.copyJobs}
          selectedJobId={copy.selectedCopyJobId}
          selectedJob={copy.selectedCopyJob}
          busy={copy.copyBusy}
          onCreateJob={copy.createCopyJob}
          onRefresh={() => copy.refreshCopyJobs(copy.selectedCopyJobId || null)}
          onSelectJob={(jobId) => copy.refreshCopyJobs(jobId)}
          onClearSelection={() => copy.refreshCopyJobs(null)}
          onControlJob={copy.controlCopyJob}
        />
      ) : navigation.workspaceModule === "management" ? (
        <LazyStorageManagementWorkspace
          roots={library.roots}
          selectedRootId={navigation.selectedRootId}
          selectedFolderPath={navigation.selectedFolderPath}
          cleanupTypes={storage.cleanupTypes}
          summary={storage.storageSummary}
          health={storage.storageHealth}
          plan={storage.cleanupPlan}
          diagnosticReport={storage.diagnosticReport}
          diagnosticPlan={storage.diagnosticPlan}
          diagnosticSelectedItemIds={storage.diagnosticSelectedItemIds}
          archivePackagePlan={storage.archivePackagePlan}
          archivePackagePreflight={storage.archivePackagePreflight}
          archivePackageLoading={storage.archivePackageLoading}
          onRootChange={(rootId) => {
            navigation.setSelectedRootId(rootId);
            storage.clearCleanupPlan();
            storage.clearDiagnosticPlan();
          }}
          onFolderChange={(folderPath) => {
            navigation.setSelectedFolderPath(folderPath);
            storage.clearCleanupPlan();
            storage.clearDiagnosticPlan();
          }}
          onToggleType={storage.toggleCleanupType}
          onRefresh={storage.refreshStorageSummary}
          onPlan={storage.createCleanupPlan}
          onExecute={storage.executeCleanupPlan}
          onToggleDiagnosticItem={storage.toggleDiagnosticPlanItem}
          onCreateArchivePackagePlan={storage.createArchivePackagePlan}
          onExecuteArchivePackagePlan={storage.executeArchivePackagePlan}
          onRestorePreflight={storage.runArchivePackageRestorePreflight}
          onError={onError}
        />
      ) : navigation.workspaceModule === "import" && library.importPlan ? (
        <ImportPreflightPanel
          plan={library.importPlan}
          updateChangedFiles={library.updateChangedFiles}
          setUpdateChangedFiles={library.setUpdateChangedFiles}
          onRegenerate={library.addRoot}
          loading={library.importPlanLoading}
        />
      ) : (
        <MediaWorkspaceContent
          error={error}
          thumbnailCoverage={library.thumbnailCoverage}
          coverage={library.coverage}
          metadataCoverage={library.metadataCoverage}
          activeJobs={jobs.scopedActiveJobs}
          centerMode={navigation.centerMode}
          imageClusters={clusters}
          imageLoupe={library.imageLoupe}
          selected={library.selected}
          visibleAssets={library.visibleAssets}
          totalAssets={library.totalAssets}
          viewMode={navigation.viewMode}
          thumbnailColumns={library.thumbnailColumns}
          showAdjustedThumbnails={library.showAdjustedThumbnails}
          thumbnailReloadToken={library.thumbnailReloadToken}
          loupeLayoutFitKey={loupeLayoutFitKey}
          isLibraryWorkspace={navigation.isLibraryWorkspace}
          onCloseLoupe={library.closeLoupe}
          onOpenClusterAsset={library.openClusterAsset}
          onBackToGrid={() => {
            navigation.setCenterMode("grid");
          }}
          onPrevious={() => library.moveLoupe(-1)}
          onNext={() => library.moveLoupe(1)}
          onSelect={library.selectAsset}
          onOpen={library.openLoupe}
          onSimilar={library.similarSearch}
          onNearEnd={library.loadMoreAssets}
          onOpenInExplorer={overlays.showExplorerContextMenu}
        />
      )}
    </CenterWorkspace>
  );
}
