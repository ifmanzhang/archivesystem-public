import { LeftSidebarCollectionsPanel } from "./LeftSidebarCollectionsPanel";
import { LeftSidebarLibraryFilters } from "./LeftSidebarLibraryFilters";
import { LeftSidebarMediaRoots } from "./LeftSidebarMediaRoots";
import { LeftSidebarRelinkPanel } from "./LeftSidebarRelinkPanel";
import { LeftSidebarSavedViewsPanel } from "./LeftSidebarSavedViewsPanel";
import { LeftSidebarTagsPanel } from "./LeftSidebarTagsPanel";
import type { LibrarySidebarProps } from "./types";

export function LibrarySidebar(props: LibrarySidebarProps) {
  return (
    <>
      <LeftSidebarMediaRoots {...props} mode="library" />
      <LeftSidebarSavedViewsPanel
        quickViews={props.quickViews}
        savedViews={props.savedViews}
        activeListingView={props.activeListingView}
        savedViewsLoading={props.savedViewsLoading}
        applyQuickView={props.applyQuickView}
        applySavedView={props.applySavedView}
        clearCurrentListingView={props.clearCurrentListingView}
        renameSavedView={props.renameSavedView}
        deleteSavedView={props.deleteSavedView}
      />
      <LeftSidebarLibraryFilters selectedMediaTypes={props.selectedMediaTypes} toggleMediaType={props.toggleMediaType} />
      <LeftSidebarRelinkPanel
        selectedRootId={props.selectedRootId}
        selectedFolderPath={props.selectedFolderPath}
        relinkPath={props.relinkPath}
        setRelinkPath={props.setRelinkPath}
        chooseRelinkFolder={props.chooseRelinkFolder}
        filenameRelink={props.filenameRelink}
        relinkCandidates={props.relinkCandidates}
        acceptRelink={props.acceptRelink}
        rejectRelink={props.rejectRelink}
      />
      <LeftSidebarTagsPanel tagFilter={props.tagFilter} setTagFilter={props.setTagFilter} tags={props.tags} />
      <LeftSidebarCollectionsPanel collections={props.collections} refreshAll={props.refreshAll} />
    </>
  );
}
