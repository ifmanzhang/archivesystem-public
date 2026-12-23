import { useEffect, useState } from "react";
import type { LibraryRoot } from "../types";
import type { ImportSurface, LibrarySurface, MediaWorkspaceModule } from "./useGalleryFilters";

export type ViewMode = "browse" | "search";
export type CenterMode = "grid" | "loupe" | "cluster";
export type FolderSelection = { root_id: string; folder_path: string };
type MediaRootMode = "library" | "image-import" | "video-import";

function selectionKey(selection: FolderSelection) {
  return `${selection.root_id}\u0000${selection.folder_path}`;
}

export function useWorkspaceNavigation() {
  const [viewMode, setViewMode] = useState<ViewMode>("browse");
  const [centerMode, setCenterMode] = useState<CenterMode>("grid");
  const [selectedRootId, setSelectedRootId] = useState("");
  const [selectedFolderPath, setSelectedFolderPath] = useState("");
  const [selectedFolders, setSelectedFolders] = useState<FolderSelection[]>([]);
  const [workspaceModule, setWorkspaceModule] = useState<MediaWorkspaceModule>("library");
  const [importSurface, setImportSurface] = useState<ImportSurface>("image");
  const [librarySurface, setLibrarySurfaceState] = useState<LibrarySurface>("browse");

  const isMediaWorkspace = workspaceModule === "import" || workspaceModule === "library";
  const isLibraryWorkspace = workspaceModule === "library";
  const showImportControls = workspaceModule === "import";
  const showImageImportActions = workspaceModule === "import" && importSurface === "image";
  const showVideoImportActions = workspaceModule === "import" && importSurface === "video";
  const showLibraryTools = workspaceModule === "library" && librarySurface === "browse";
  const mediaRootMode: MediaRootMode = workspaceModule === "import" ? (importSurface === "image" ? "image-import" : "video-import") : "library";

  function resetToBrowseGrid() {
    setViewMode("browse");
    setCenterMode("grid");
  }

  function setLibrarySurface(surface: LibrarySurface) {
    setLibrarySurfaceState(surface);
    if (surface === "browse") {
      resetToBrowseGrid();
    } else {
      setCenterMode("cluster");
    }
  }

  function selectFolder(root: LibraryRoot, folderPath = "") {
    const next = { root_id: root.root_id, folder_path: folderPath };
    setSelectedRootId(next.root_id);
    setSelectedFolderPath(next.folder_path);
    setSelectedFolders([next]);
    resetToBrowseGrid();
  }

  function toggleFolderSelection(root: LibraryRoot, folderPath = "") {
    const next = { root_id: root.root_id, folder_path: folderPath };
    setSelectedFolders((current) => {
      const key = selectionKey(next);
      const exists = current.some((selection) => selectionKey(selection) === key);
      const updated = exists ? current.filter((selection) => selectionKey(selection) !== key) : [...current, next];
      const primary = exists ? updated[updated.length - 1] : next;
      setSelectedRootId(primary?.root_id || "");
      setSelectedFolderPath(primary?.folder_path || "");
      return updated;
    });
    resetToBrowseGrid();
  }

  function selectFolderRange(selections: FolderSelection[], primary: FolderSelection) {
    setSelectedFolders(selections);
    setSelectedRootId(primary.root_id);
    setSelectedFolderPath(primary.folder_path);
    resetToBrowseGrid();
  }

  useEffect(() => {
    if (workspaceModule !== "library") {
      setLibrarySurfaceState("browse");
      resetToBrowseGrid();
    }
  }, [workspaceModule]);

  useEffect(() => {
    if (workspaceModule === "library") {
      setLibrarySurfaceState(centerMode === "cluster" ? "cluster" : "browse");
    }
  }, [centerMode, workspaceModule]);

  return {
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
    resetToBrowseGrid,
    selectFolder,
    toggleFolderSelection,
    selectFolderRange,
  };
}
