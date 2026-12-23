import { CopyCheck } from "lucide-react";
import { CopyLocationPanel } from "../components/CopyLocationPanel";
import { ImportPreflightRightRail } from "../components/ImportPreflightPanel";
import { InspectorPanel } from "../components/InspectorPanel";
import { PanelHeader } from "../components/PanelHeader";
import { LazyClusterRightRailSummary } from "../features/image-clusters";
import { LazyStorageRightRailSummary } from "../features/storage";
import { RightRailChrome } from "./right-rail/RightRailChrome";
import type {
  WorkspaceClustersCapability,
  WorkspaceCopyCapability,
  WorkspaceLayoutCapability,
  WorkspaceLibraryCapability,
  WorkspaceNavigationCapability,
  WorkspaceStorageCapability,
} from "./useWorkspaceController";

type WorkspaceRightRailProps = {
  layout: WorkspaceLayoutCapability;
  navigation: WorkspaceNavigationCapability;
  library: WorkspaceLibraryCapability;
  clusters: WorkspaceClustersCapability;
  storage: WorkspaceStorageCapability;
  copy: WorkspaceCopyCapability;
};

export function WorkspaceRightRail({ layout, navigation, library, clusters, storage, copy }: WorkspaceRightRailProps) {
  const chrome = (
    <RightRailChrome
      collapsed={layout.rightRailCollapsed}
      onToggleCollapsed={() => layout.setRightRailCollapsed(!layout.rightRailCollapsed)}
      onResizeStart={(event) => layout.startRailResize("right", event)}
    />
  );

  if (navigation.workspaceModule === "copy") {
    return (
      <aside className={layout.rightRailCollapsed ? "right-panel collapsed" : "right-panel"}>
        {chrome}
        <div className="right-panel-content">
          <CopyLocationPanel
            kind="destination"
            paths={copy.copyDestinationPaths}
            activeJob={copy.selectedCopyJob}
            onChoose={copy.addCopyDestinationFolder}
            onRemove={copy.removeCopyDestinationPath}
          />
        </div>
      </aside>
    );
  }

  if (navigation.isMediaWorkspace) {
    if (navigation.showImportControls && library.importPlan) {
      return (
        <aside className={layout.rightRailCollapsed ? "right-panel collapsed" : "right-panel"}>
          {chrome}
          <ImportPreflightRightRail
            plan={library.importPlan}
            updateChangedFiles={library.updateChangedFiles}
            importExecuting={library.importExecuting}
            onExecute={library.executeImportPlan}
          />
        </aside>
      );
    }
    if (navigation.centerMode === "cluster") {
      return (
        <aside className={layout.rightRailCollapsed ? "right-panel collapsed" : "right-panel"}>
          {chrome}
          <LazyClusterRightRailSummary imageClusters={clusters} />
        </aside>
      );
    }
    return (
      <InspectorPanel
        asset={library.selected}
        collections={library.collections}
        hidePreview={navigation.centerMode === "loupe"}
        loupeActive={navigation.centerMode === "loupe"}
        imageLoupe={library.imageLoupe}
        imageAdjustmentCopyTargetCount={library.imageAdjustmentCopyTargetCount}
        thumbnailReloadToken={library.thumbnailReloadToken}
        collapsed={layout.rightRailCollapsed}
        showSimilarAction={navigation.isLibraryWorkspace}
        onResizeStart={(event) => layout.startRailResize("right", event)}
        onToggleCollapsed={() => layout.setRightRailCollapsed(!layout.rightRailCollapsed)}
        onClose={() => library.setSelected(null)}
        onSimilar={library.similarSearch}
        onCopyImageAdjustmentsToVisible={library.copyImageAdjustmentsToVisible}
        onSaved={(asset) => {
          library.setSelected(asset);
          library.refreshAll();
        }}
      />
    );
  }

  if (navigation.workspaceModule === "management") {
    return (
      <aside className={layout.rightRailCollapsed ? "right-panel collapsed" : "right-panel"}>
        {chrome}
        <LazyStorageRightRailSummary storage={storage} />
      </aside>
    );
  }

  return (
    <aside className={layout.rightRailCollapsed ? "right-panel collapsed" : "right-panel"}>
      {chrome}
      <div className="right-panel-content">
        <PanelHeader icon={<CopyCheck size={15} />} title="拷贝校验" />
        <p className="muted">源目录只读。程序只会在目标目录写入临时文件和校验通过后的最终文件。</p>
        <p className="muted">默认算法：xxHash64。MD5 和 SHA-1 仅用于兼容外部流程。</p>
      </div>
    </aside>
  );
}
