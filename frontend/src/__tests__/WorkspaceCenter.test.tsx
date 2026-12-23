import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { WorkspaceCenter, type WorkspaceCenterProps } from "../workspace/WorkspaceCenter";

vi.mock("../components/MediaWorkspaceContent", () => ({
  MediaWorkspaceContent: (props: { onBackToGrid: () => void }) => (
    <button onClick={props.onBackToGrid}>mock back to grid</button>
  ),
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function makeProps(): WorkspaceCenterProps {
  const layout = {
    filterBarCollapsed: false,
    filmstripCollapsed: false,
    filmstripHeight: 160,
    leftRailCollapsed: false,
    leftRailWidth: 320,
    rightRailCollapsed: false,
    rightRailWidth: 360,
  } satisfies WorkspaceCenterProps["layout"];
  const navigation = {
    centerMode: "cluster",
    isLibraryWorkspace: true,
    isMediaWorkspace: true,
    selectedFolderPath: "",
    selectedRootId: "",
    setCenterMode: vi.fn(),
    setSelectedFolderPath: vi.fn(),
    setSelectedRootId: vi.fn(),
    viewMode: "browse",
    workspaceModule: "library",
  } satisfies WorkspaceCenterProps["navigation"];
  const library = {
    addRoot: vi.fn(),
    closeLoupe: vi.fn(),
    coverage: null,
    imageLoupe: {} as WorkspaceCenterProps["library"]["imageLoupe"],
    importPlan: null,
    importPlanLoading: false,
    loadMoreAssets: vi.fn(),
    metadataCoverage: null,
    moveLoupe: vi.fn(),
    openClusterAsset: vi.fn(),
    openLoupe: vi.fn(),
    roots: [],
    selected: null,
    selectAsset: vi.fn(),
    setUpdateChangedFiles: vi.fn(),
    showAdjustedThumbnails: false,
    similarSearch: vi.fn(),
    thumbnailColumns: 6,
    thumbnailCoverage: null,
    thumbnailReloadToken: 0,
    totalAssets: 0,
    updateChangedFiles: null,
    visibleAssets: [],
  } satisfies WorkspaceCenterProps["library"];
  const jobs = {
    scopedActiveJobs: [],
  } satisfies WorkspaceCenterProps["jobs"];
  const clusters = {
    clusterBusy: false,
    clusterJob: null,
    clusterResult: null,
    clusterTightness: "standard",
    clusterSimilarityPreset: "balanced_visual",
    clusterSimilarityWeights: null,
    setClusterSimilarityPreset: vi.fn(),
    setClusterSimilarityWeights: vi.fn(),
    selectedClusterId: null,
    setSelectedClusterId: vi.fn(),
    expandedClusterIds: [],
    clusterPages: {},
    singletonPage: null,
    clusterError: "",
    clusterDecisionDialog: null,
    startClusterAnalysis: vi.fn(),
    refreshClusterAnalysis: vi.fn(),
    refreshClusterJob: vi.fn(),
    loadClusterPage: vi.fn(),
    loadSingletonPage: vi.fn(),
    setClusterTightnessAndRestart: vi.fn(),
    clearClusterResult: vi.fn(),
    openClusterGraph: vi.fn(),
    openOrStartClusterGraph: vi.fn(),
    toggleClusterExpanded: vi.fn(),
    backfillMissingVectorsForCurrentScope: vi.fn(),
    resolveMissingVectorDecision: vi.fn(),
    resolveLargeScopeDecision: vi.fn(),
    cancelClusterDecision: vi.fn(),
  } satisfies WorkspaceCenterProps["clusters"];
  const storage = {
    archivePackageLoading: false,
    archivePackagePlan: null,
    archivePackagePreflight: null,
    cleanupPlan: null,
    cleanupTypes: ["thumbnails"],
    clearCleanupPlan: vi.fn(),
    clearDiagnosticPlan: vi.fn(),
    createArchivePackagePlan: vi.fn(),
    createCleanupPlan: vi.fn(),
    diagnosticPlan: null,
    diagnosticReport: null,
    diagnosticSelectedItemIds: [],
    executeArchivePackagePlan: vi.fn(),
    executeCleanupPlan: vi.fn(),
    refreshStorageSummary: vi.fn(),
    runArchivePackageRestorePreflight: vi.fn(),
    storageHealth: null,
    storageSummary: null,
    toggleCleanupType: vi.fn(),
    toggleDiagnosticPlanItem: vi.fn(),
  } satisfies WorkspaceCenterProps["storage"];
  const copy = {
    controlCopyJob: vi.fn(),
    copyAlgorithm: "xxhash64",
    copyBusy: false,
    copyDestinationPath: "",
    copyDestinationPaths: [],
    copyJobs: [],
    copySourcePath: "",
    copySourcePaths: [],
    createCopyJob: vi.fn(),
    refreshCopyJobs: vi.fn(),
    selectedCopyJob: null,
    selectedCopyJobId: "",
    setCopyAlgorithm: vi.fn(),
  } satisfies WorkspaceCenterProps["copy"];
  const overlays = {
    showExplorerContextMenu: vi.fn(),
  } satisfies WorkspaceCenterProps["overlays"];

  return {
    layout,
    navigation,
    library,
    jobs,
    clusters,
    storage,
    copy,
    overlays,
    error: "",
    onError: vi.fn(),
  };
}

describe("WorkspaceCenter cluster navigation", () => {
  it("returns to the grid without clearing the active cluster job or result", () => {
    const props = makeProps();

    render(<WorkspaceCenter {...props} />);

    fireEvent.click(screen.getByRole("button", { name: "mock back to grid" }));

    expect(props.navigation.setCenterMode).toHaveBeenCalledWith("grid");
    expect(props.clusters.clearClusterResult).not.toHaveBeenCalled();
  });
});
