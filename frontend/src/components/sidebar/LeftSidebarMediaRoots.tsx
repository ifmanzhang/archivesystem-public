import { FileText, FolderOpen, FolderPlus, HardDrive, Image as ImageIcon, ListFilter, ShieldCheck, Sparkles, Trash2 } from "lucide-react";
import { DirectoryRoot } from "../DirectoryTree";
import { PanelHeader } from "../PanelHeader";
import { VideoShotSettingsPanel, VideoStageButtons } from "../VideoImportControls";
import type { MediaRootsPanelProps } from "./types";
import type { DirectoryTreeNode, LibraryRoot, LibraryRootTree } from "../../types";

function flattenRootSelections(rootTree: LibraryRootTree[]) {
  const selections: { root: LibraryRoot; folder_path: string }[] = [];
  function visit(root: LibraryRootTree, node: DirectoryTreeNode) {
    for (const child of node.children) {
      selections.push({ root, folder_path: child.path });
      visit(root, child);
    }
  }
  for (const root of rootTree) {
    selections.push({ root, folder_path: "" });
    visit(root, root.tree);
  }
  return selections;
}

export function LeftSidebarMediaRoots(props: MediaRootsPanelProps) {
  const showImportControls = props.mode === "image-import" || props.mode === "video-import";
  const showImageImportActions = props.mode === "image-import";
  const showVideoImportActions = props.mode === "video-import";
  const showLibraryTools = props.mode === "library";
  const rootScopedActionDisabled = !props.selectedRootId || props.directoryActionInFlight;
  const folderScopedActionDisabled = !props.selectedRootId || !props.selectedFolderPath || props.directoryActionInFlight;
  const selectedCount = props.selectedFolders.length;

  function handleFolderClick(event: React.MouseEvent, root: LibraryRoot, folderPath = "") {
    if (event.shiftKey) {
      const flattened = flattenRootSelections(props.rootTree);
      const currentIndex = flattened.findIndex((item) => item.root.root_id === root.root_id && item.folder_path === folderPath);
      const anchorIndex = flattened.findIndex((item) => item.root.root_id === props.selectedRootId && item.folder_path === props.selectedFolderPath);
      if (currentIndex >= 0 && anchorIndex >= 0) {
        const [start, end] = currentIndex < anchorIndex ? [currentIndex, anchorIndex] : [anchorIndex, currentIndex];
        props.selectFolderRange(
          flattened.slice(start, end + 1).map((item) => ({ root_id: item.root.root_id, folder_path: item.folder_path })),
          { root_id: root.root_id, folder_path: folderPath },
        );
        return;
      }
    }
    if (event.ctrlKey || event.metaKey) {
      props.toggleFolderSelection(root, folderPath);
      return;
    }
    props.selectFolder(root, folderPath);
  }

  return (
    <>
      <section className="panel">
        <div className="directory-toolbar">
        <PanelHeader icon={<HardDrive size={15} />} title="目录" />
        {showImportControls && (
          <div className="root-form">
            <input value={props.rootPath} onChange={(event) => props.setRootPath(event.target.value)} placeholder="D:\\Photos" />
            <button title="选择 Windows 文件夹" onClick={props.chooseWindowsFolder} disabled={props.pickingFolder}>
              <FolderOpen size={16} />
            </button>
            <button title="预览导入" onClick={props.addRoot} disabled={!props.rootPath.trim() || props.importPlanLoading}>
              <FolderPlus size={16} />
            </button>
          </div>
        )}
        {showImageImportActions && (
          <label className="import-option-row" title="导入时包含 .jpg / .jpeg 文件；默认不导入">
            <input type="checkbox" checked={props.includeJpegsOnImport} onChange={(event) => props.setIncludeJpegsOnImport(event.target.checked)} />
            <span>导入 JPG / JPEG</span>
          </label>
        )}
        <div className="root-list-label">素材目录 · {props.rootTree.length}{selectedCount > 1 ? ` · 已选 ${selectedCount}` : ""}</div>
        <div className="directory-action-strip">
          {showImageImportActions && (
            <>
              <button
                title="读取所选目录元数据"
                disabled={rootScopedActionDisabled}
                onClick={() => props.selectedRootId && props.backfillMetadata(props.selectedRootId, props.selectedFolderPath)}
              >
                <FileText size={14} />
              </button>
              <button
                title="为所选目录补缩略图"
                disabled={rootScopedActionDisabled}
                onClick={() => props.selectedRootId && props.backfillThumbnails(props.selectedRootId, props.selectedFolderPath)}
              >
                <ImageIcon size={14} />
              </button>
              <button
                title="为所选目录补向量索引"
                disabled={rootScopedActionDisabled}
                onClick={() => props.selectedRootId && props.backfillEmbeddings(props.selectedRootId, props.selectedFolderPath)}
              >
                <Sparkles size={14} />
              </button>
            </>
          )}
          {showVideoImportActions && (
            <VideoStageButtons
              compact
              disabled={rootScopedActionDisabled}
              onRun={(stage) => props.selectedRootId && props.processVideoStage(stage, props.selectedRootId, props.selectedFolderPath)}
              onRunAll={() => props.selectedRootId && props.processVideos(props.selectedRootId, props.selectedFolderPath)}
            />
          )}
          {showLibraryTools && (
            <>
              <button
                title="按文件名查找重连候选"
                disabled={folderScopedActionDisabled || !props.relinkPath.trim()}
                onClick={() => props.filenameRelink(props.selectedRootId, props.selectedFolderPath)}
              >
                <ListFilter size={14} />
              </button>
              <button
                title="按哈希查找重连候选"
                disabled={folderScopedActionDisabled || !props.relinkPath.trim()}
                onClick={() => props.hashRelink(props.selectedRootId, props.selectedFolderPath)}
              >
                <ShieldCheck size={14} />
              </button>
            </>
          )}
          <button
            title="删除所选素材目录"
            disabled={!props.selectedRoot || !!props.selectedFolderPath}
            onClick={() => props.selectedRoot && props.setRootDeleteTarget(props.selectedRoot)}
          >
            <Trash2 size={14} />
          </button>
        </div>
        </div>
        <div className="tree-list">
          {props.rootTree.map((root) => (
            <DirectoryRoot
              key={root.root_id}
              mode={props.mode}
              root={root}
              selectedRootId={props.selectedRootId}
              selectedFolderPath={props.selectedFolderPath}
              selectedFolders={props.selectedFolders}
              onFolderClick={handleFolderClick}
              onBackfillThumbnails={props.backfillThumbnails}
              onBackfillEmbeddings={props.backfillEmbeddings}
              onProcessVideos={props.processVideos}
              onProcessVideoStage={props.processVideoStage}
              onLocate={(root) => {
                props.setRootLocateTarget(root);
                props.setRelinkPath("");
                props.setAutoUpdateChildren(true);
              }}
              onFilenameRelink={props.filenameRelink}
              onHashRelink={props.hashRelink}
              onDelete={props.setRootDeleteTarget}
              onOpenInExplorer={(event, rootId, folderPath, title) =>
                props.showExplorerContextMenu(event, title, { kind: "folder", rootId, folderPath: folderPath || "" })
              }
            />
          ))}
          {!props.rootTree.length && <p className="empty-copy">暂无素材目录</p>}
        </div>
      </section>
      {showVideoImportActions && <VideoShotSettingsPanel value={props.videoShotSettings} onChange={props.setVideoShotSettings} />}
    </>
  );
}
