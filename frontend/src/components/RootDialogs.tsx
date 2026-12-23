import { X } from "lucide-react";
import type { LibraryRoot, LibraryRootTree } from "../types";

export function RootDeleteDialog({
  root,
  onCancel,
  onRemove,
  onPurgeDerived,
}: {
  root: LibraryRoot;
  onCancel: () => void;
  onRemove: () => void;
  onPurgeDerived: () => void;
}) {
  return (
    <div className="modal-backdrop">
      <section className="modal compact-modal">
        <div className="dialog-header">
          <h2>删除导入目录？</h2>
          <button onClick={onCancel} autoFocus>
            <X size={16} />
          </button>
        </div>
        <p className="muted">
          {root.display_name}
          <br />
          本地目录记录
        </p>
        <p className="muted">
          这些操作都不会删除、移动或改名原始素材。清理派生数据只会删除 ArchiveSystem 生成的缩略图、全分辨率预览和/或向量索引。
        </p>
        <div className="dialog-actions">
          <button onClick={onCancel}>取消</button>
          <button onClick={onRemove}>仅移除目录记录</button>
          <button className="danger" onClick={onPurgeDerived}>
            移除目录并删除缩略图、预览和向量
          </button>
        </div>
      </section>
    </div>
  );
}

export function RootLocateDialog({
  root,
  path,
  autoUpdateChildren,
  onPathChange,
  onChoose,
  onAutoUpdateChildrenChange,
  onCancel,
  onConfirm,
}: {
  root: LibraryRootTree;
  path: string;
  autoUpdateChildren: boolean;
  onPathChange: (value: string) => void;
  onChoose: () => void;
  onAutoUpdateChildrenChange: (value: boolean) => void;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  const counts = root.file_status_counts || {};
  return (
    <div className="modal-backdrop">
      <section className="modal compact-modal">
        <div className="dialog-header">
          <h2>重新定位素材目录</h2>
          <button onClick={onCancel} autoFocus>
            <X size={16} />
          </button>
        </div>
        <p className="muted">
          {root.display_name}
          <br />
          当前状态：{root.status === "offline" ? "离线" : "在线"} · 缺失 {counts.missing || 0} · 需校验 {counts.needs_verify || 0}
        </p>
        <div className="path-bar">
          <input value={path} onChange={(event) => onPathChange(event.target.value)} placeholder="选择新的父目录路径" />
          <button onClick={onChoose}>选择目录</button>
        </div>
        <label className="checkbox-row">
          <input type="checkbox" checked={autoUpdateChildren} onChange={(event) => onAutoUpdateChildrenChange(event.target.checked)} />
          自动更换子文件夹路径，并按原相对路径逐文件名确认
        </label>
        <div className="dialog-actions">
          <button onClick={onCancel}>取消</button>
          <button className="primary" onClick={onConfirm} disabled={!path.trim()}>
            确认重连
          </button>
        </div>
      </section>
    </div>
  );
}
