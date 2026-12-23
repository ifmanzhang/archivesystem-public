import { DirectoryPicker } from "../components/DirectoryPicker";
import { ExplorerContextMenu } from "../components/ExplorerContextMenu";
import { FilmstripPanel } from "../components/FilmstripPanel";
import { RootDeleteDialog, RootLocateDialog } from "../components/RootDialogs";
import { VideoProxyCacheWarning } from "../features/storage";
import type {
  WorkspaceLayoutCapability,
  WorkspaceLibraryCapability,
  WorkspaceNavigationCapability,
  WorkspaceOverlaysCapability,
} from "./useWorkspaceController";

type WorkspaceOverlaysProps = {
  layout: WorkspaceLayoutCapability;
  navigation: WorkspaceNavigationCapability;
  library: WorkspaceLibraryCapability;
  overlays: WorkspaceOverlaysCapability;
};

export function WorkspaceOverlays({ layout, navigation, library, overlays }: WorkspaceOverlaysProps) {
  const rootDeleteTarget = overlays.rootDeleteTarget;
  const rootLocateTarget = overlays.rootLocateTarget;
  const explorerContextMenu = overlays.explorerContextMenu;

  return (
    <>
      {navigation.isMediaWorkspace && !(navigation.workspaceModule === "library" && navigation.librarySurface === "cluster") && (
        <FilmstripPanel
          collapsed={layout.filmstripCollapsed}
          setCollapsed={layout.setFilmstripCollapsed}
          startResize={layout.startFilmstripResize}
          assets={library.visibleAssets}
          selected={library.selected}
          thumbnailReloadToken={library.thumbnailReloadToken}
          onSelect={library.selectAsset}
          onOpen={library.openLoupe}
          onOpenInExplorer={overlays.showExplorerContextMenu}
        />
      )}
      <VideoProxyCacheWarning
        warning={overlays.videoProxyCacheWarning.warning}
        onOpenStorage={overlays.videoProxyCacheWarning.openStorage}
        onSnoozeToday={overlays.videoProxyCacheWarning.snoozeToday}
        onDismiss={overlays.videoProxyCacheWarning.dismiss}
      />

      {overlays.pickerOpen && (
        <DirectoryPicker
          onCancel={() => overlays.setPickerOpen(false)}
          onChoose={(path) => {
            library.setRootPath(path);
            overlays.setPickerOpen(false);
          }}
        />
      )}
      {rootDeleteTarget && (
        <RootDeleteDialog
          root={rootDeleteTarget}
          onCancel={() => overlays.setRootDeleteTarget(null)}
          onRemove={() => overlays.removeRoot(rootDeleteTarget, false)}
          onPurgeDerived={() =>
            overlays.removeRootAfterCleanup(rootDeleteTarget, ["thumbnails", "full_previews", "video_proxies", "video_keyframes", "embeddings"])
          }
        />
      )}
      {rootLocateTarget && (
        <RootLocateDialog
          root={rootLocateTarget}
          path={overlays.relinkPath}
          autoUpdateChildren={overlays.autoUpdateChildren}
          onPathChange={overlays.setRelinkPath}
          onChoose={overlays.chooseRelinkFolder}
          onAutoUpdateChildrenChange={overlays.setAutoUpdateChildren}
          onCancel={() => overlays.setRootLocateTarget(null)}
          onConfirm={() => overlays.locateRoot(rootLocateTarget, overlays.relinkPath, overlays.autoUpdateChildren)}
        />
      )}
      {explorerContextMenu && (
        <ExplorerContextMenu
          menu={explorerContextMenu}
          onOpen={() => overlays.openContextTargetInExplorer(explorerContextMenu.target)}
          onClose={() => overlays.setExplorerContextMenu(null)}
        />
      )}
    </>
  );
}
