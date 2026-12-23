import type React from "react";
import type { CanonicalJob } from "../../features/jobs";
import type { ActiveListingView, CollectionInfo, CopyJob, LibraryRoot, LibraryRootTree, QuickView, RelinkCandidate, SavedView, TagInfo } from "../../types";
import type { SelectedMediaType } from "../../hooks/useGalleryFilters";
import type { FolderSelection } from "../../hooks/useWorkspaceNavigation";
import type { VideoShotSettings, VideoStageName } from "../VideoImportControls";

export type SidebarChromeProps = {
  leftRailCollapsed: boolean;
  setLeftRailCollapsed: (value: boolean) => void;
  startRailResize: (side: "left" | "right", event: React.MouseEvent<HTMLButtonElement>) => void;
};

export type SidebarJobsProps = {
  activeJobs: CanonicalJob[];
  cancelJob: (jobId: string) => void;
  pauseJob: (jobId: string) => void;
  resumeJob: (jobId: string) => void;
};

export type LeftSidebarProps = SidebarChromeProps &
  SidebarJobsProps & {
    children?: React.ReactNode;
  };

export type CopySidebarProps = {
  copySourcePaths: string[];
  selectedCopyJob: CopyJob | null;
  onAddCopySource: () => void;
  onRemoveCopySource: (path: string) => void;
};

export type MediaSidebarMode = "library" | "image-import" | "video-import";

export type MediaRootsPanelProps = {
  mode: MediaSidebarMode;
  rootPath: string;
  setRootPath: (value: string) => void;
  chooseWindowsFolder: () => void;
  pickingFolder: boolean;
  addRoot: () => void;
  importPlanLoading: boolean;
  includeJpegsOnImport: boolean;
  setIncludeJpegsOnImport: (value: boolean) => void;
  rootTree: LibraryRootTree[];
  selectedRoot: LibraryRoot | undefined;
  selectedRootId: string;
  selectedFolderPath: string;
  selectedFolders: FolderSelection[];
  directoryActionInFlight: boolean;
  selectFolder: (root: LibraryRoot, folderPath?: string) => void;
  toggleFolderSelection: (root: LibraryRoot, folderPath?: string) => void;
  selectFolderRange: (selections: FolderSelection[], primary: FolderSelection) => void;
  backfillMetadata: (rootId: string, folderPath?: string) => void;
  backfillThumbnails: (rootId: string, folderPath?: string) => void;
  backfillEmbeddings: (rootId: string, folderPath?: string) => void;
  processVideos: (rootId: string, folderPath?: string) => void;
  processVideoStage: (stage: VideoStageName, rootId: string, folderPath?: string) => void;
  setRootLocateTarget: (root: LibraryRootTree) => void;
  setRelinkPath: (value: string) => void;
  setAutoUpdateChildren: (value: boolean) => void;
  filenameRelink: (rootId: string, folderPath?: string) => void;
  hashRelink: (rootId: string, folderPath?: string) => void;
  setRootDeleteTarget: (root: LibraryRoot) => void;
  showExplorerContextMenu: (event: React.MouseEvent, title: string, target: { kind: "folder"; rootId: string; folderPath: string }) => void;
  videoShotSettings: VideoShotSettings;
  setVideoShotSettings: (value: VideoShotSettings) => void;
  relinkPath: string;
};

export type LibraryFiltersPanelProps = {
  selectedMediaTypes: SelectedMediaType[];
  toggleMediaType: (mediaType: SelectedMediaType) => void;
};

export type RelinkPanelProps = {
  selectedRootId: string;
  selectedFolderPath: string;
  relinkPath: string;
  setRelinkPath: (value: string) => void;
  chooseRelinkFolder: () => void;
  filenameRelink: (rootId: string, folderPath?: string) => void;
  relinkCandidates: RelinkCandidate[];
  acceptRelink: (candidateId: string) => void;
  rejectRelink: (candidateId: string) => void;
};

export type TagsPanelProps = {
  tagFilter: string;
  setTagFilter: (value: string) => void;
  tags: TagInfo[];
};

export type CollectionsPanelProps = {
  collections: CollectionInfo[];
  refreshAll: () => Promise<void>;
};

export type SavedViewsPanelProps = {
  quickViews: QuickView[];
  savedViews: SavedView[];
  activeListingView: ActiveListingView;
  savedViewsLoading: boolean;
  applyQuickView: (view: QuickView) => void;
  applySavedView: (view: SavedView) => void;
  clearCurrentListingView: () => void;
  renameSavedView: (view: SavedView, name: string) => Promise<void>;
  deleteSavedView: (view: SavedView) => Promise<void>;
};

type MediaRootsContainerProps = Omit<MediaRootsPanelProps, "mode">;

export type LibrarySidebarProps = MediaRootsContainerProps &
  LibraryFiltersPanelProps &
  RelinkPanelProps &
  TagsPanelProps &
  CollectionsPanelProps &
  SavedViewsPanelProps;
