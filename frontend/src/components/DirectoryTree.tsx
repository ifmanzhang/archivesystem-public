import { useState } from "react";
import { ChevronRight, ChevronsUpDown, Folder } from "lucide-react";
import type { DirectoryTreeNode, LibraryRoot, LibraryRootTree } from "../types";
import type { FolderSelection } from "../hooks/useWorkspaceNavigation";

type WorkspaceModule = "copy" | "image-import" | "video-import" | "library" | "storage";
type VideoStage = "proxy" | "shot-detect" | "keyframes" | "embeddings" | "cleanup-proxies";

function isFolderSelected(selectedFolders: FolderSelection[], rootId: string, folderPath: string) {
  return selectedFolders.some((selection) => selection.root_id === rootId && selection.folder_path === folderPath);
}

export function DirectoryRoot({
  mode,
  root,
  selectedFolders,
  onFolderClick,
  onBackfillThumbnails,
  onBackfillEmbeddings,
  onProcessVideos,
  onProcessVideoStage,
  onLocate,
  onFilenameRelink,
  onHashRelink,
  onDelete,
  onOpenInExplorer,
}: {
  mode: WorkspaceModule;
  root: LibraryRootTree;
  selectedRootId: string;
  selectedFolderPath: string;
  selectedFolders: FolderSelection[];
  onFolderClick: (event: React.MouseEvent, root: LibraryRoot, folderPath?: string) => void;
  onBackfillThumbnails: (rootId: string, folderPath?: string) => void;
  onBackfillEmbeddings: (rootId: string, folderPath?: string) => void;
  onProcessVideos: (rootId: string, folderPath?: string) => void;
  onProcessVideoStage: (stage: VideoStage, rootId: string, folderPath?: string) => void;
  onLocate: (root: LibraryRootTree) => void;
  onFilenameRelink: (rootId: string, folderPath?: string) => void;
  onHashRelink: (rootId: string, folderPath?: string) => void;
  onDelete: (root: LibraryRoot) => void;
  onOpenInExplorer: (event: React.MouseEvent, rootId: string, folderPath: string, title: string) => void;
}) {
  void onBackfillThumbnails;
  void onBackfillEmbeddings;
  void onProcessVideos;
  void onProcessVideoStage;
  void onLocate;
  void onFilenameRelink;
  void onHashRelink;
  void onDelete;
  const [expanded, setExpanded] = useState(true);
  const selected = isFolderSelected(selectedFolders, root.root_id, "");
  const hasChildren = root.tree.children.length > 0;
  return (
    <div className="directory-root">
      <div className={selected ? "root-row selected" : "root-row"} onContextMenu={(event) => onOpenInExplorer(event, root.root_id, "", root.display_name)}>
        <button className="tree-toggle" title="展开目录" onClick={() => setExpanded(!expanded)}>
          <ChevronsUpDown size={14} />
        </button>
        <button className="root-label" onClick={(event) => onFolderClick(event, root, "")}>
          <strong>{root.display_name}</strong>
          <span>{root.asset_count}</span>
        </button>
      </div>
      {!hasChildren && <div className="directory-empty">素材在根目录，没有子文件夹可展开</div>}
      {expanded && hasChildren && (
        <div className="directory-children">
          {root.tree.children.map((node) => (
            <DirectoryNode
              key={node.path}
              node={node}
              root={root}
              selectedFolders={selectedFolders}
              onFolderClick={onFolderClick}
              mode={mode}
              onBackfillEmbeddings={onBackfillEmbeddings}
              onProcessVideos={onProcessVideos}
              onProcessVideoStage={onProcessVideoStage}
              onOpenInExplorer={onOpenInExplorer}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function DirectoryNode({
  node,
  root,
  selectedFolders,
  onFolderClick,
  mode,
  onBackfillEmbeddings,
  onProcessVideos,
  onProcessVideoStage,
  onOpenInExplorer,
}: {
  node: DirectoryTreeNode;
  root: LibraryRoot;
  selectedFolders: FolderSelection[];
  onFolderClick: (event: React.MouseEvent, root: LibraryRoot, folderPath?: string) => void;
  mode: WorkspaceModule;
  onBackfillEmbeddings: (rootId: string, folderPath?: string) => void;
  onProcessVideos: (rootId: string, folderPath?: string) => void;
  onProcessVideoStage: (stage: VideoStage, rootId: string, folderPath?: string) => void;
  onOpenInExplorer: (event: React.MouseEvent, rootId: string, folderPath: string, title: string) => void;
}) {
  void mode;
  void onBackfillEmbeddings;
  void onProcessVideos;
  void onProcessVideoStage;
  const [expanded, setExpanded] = useState(false);
  const selected = isFolderSelected(selectedFolders, root.root_id, node.path);
  return (
    <div className="directory-node">
      <div className={selected ? "directory-row selected" : "directory-row"} onContextMenu={(event) => onOpenInExplorer(event, root.root_id, node.path, node.name)}>
        <button className="tree-toggle" title="展开目录" onClick={() => setExpanded(!expanded)} disabled={!node.children.length}>
          <ChevronRight className={expanded ? "expanded" : ""} size={13} />
        </button>
        <button className="folder-label" onClick={(event) => onFolderClick(event, root, node.path)} title={node.path}>
          <Folder size={14} />
          <span>{node.name}</span>
          <small>{node.asset_count}</small>
        </button>
      </div>
      {expanded && node.children.length > 0 && (
        <div className="directory-children">
          {node.children.map((child) => (
            <DirectoryNode
              key={child.path}
              node={child}
              root={root}
              selectedFolders={selectedFolders}
              onFolderClick={onFolderClick}
              mode={mode}
              onBackfillEmbeddings={onBackfillEmbeddings}
              onProcessVideos={onProcessVideos}
              onProcessVideoStage={onProcessVideoStage}
              onOpenInExplorer={onOpenInExplorer}
            />
          ))}
        </div>
      )}
    </div>
  );
}
