import { Plus, X } from "lucide-react";
import type { CopyJob } from "../types";
import { formatBytes, formatDate } from "../utils/formatting";

type CopyRoot = {
  path: string;
  label: string;
};

function rootsFromPaths(paths: string[]): CopyRoot[] {
  return paths.map((path) => ({ path, label: path.split(/[\\/]/).filter(Boolean).at(-1) || path }));
}

export function CopyLocationPanel({
  kind,
  path = "",
  paths,
  activeJob,
  onChoose,
  onRemove,
}: {
  kind: "source" | "destination";
  path?: string;
  paths?: string[];
  activeJob: CopyJob | null;
  onChoose: () => void;
  onRemove?: (path: string) => void;
}) {
  const configuredRoots = rootsFromPaths(paths?.length ? paths : path ? [path] : []);
  const activeRoots =
    kind === "source"
      ? activeJob?.source_roots || (activeJob?.source_root_path ? [{ path: activeJob.source_root_path, label: activeJob.source_root_label }] : [])
      : activeJob?.destination_roots || (activeJob?.destination_root_path ? [{ path: activeJob.destination_root_path, label: activeJob.destination_root_label }] : []);
  const roots = activeRoots.length ? activeRoots : configuredRoots;
  const label = kind === "source" ? "源文件夹" : "目标文件夹";
  const emptyText = `点击添加${label}`;
  const totalFiles = activeJob ? (kind === "source" ? activeJob.total_files : activeJob.verified_files) : null;
  const totalBytes = activeJob ? (kind === "source" ? activeJob.total_bytes : activeJob.copied_bytes) : null;

  return (
    <section className="copy-location-panel" onDoubleClick={onChoose}>
      <div className="copy-location-head">
        <strong>{kind === "source" && roots.length > 1 ? `合并源：${roots.length} 个文件夹` : label}</strong>
        <button title={`添加${label}`} onClick={onChoose}>
          <Plus size={15} />
        </button>
      </div>
      {roots.length ? (
        <ul className="copy-location-list">
          {roots.map((root) => (
            <li key={root.path} title={root.path}>
              <span>
                <strong>{root.label}</strong>
                <small>{root.path}</small>
              </span>
              {!activeJob && onRemove ? (
                <button title={`移除 ${root.label}`} onClick={() => onRemove(root.path)}>
                  <X size={14} />
                </button>
              ) : null}
            </li>
          ))}
        </ul>
      ) : (
        <p>{emptyText}</p>
      )}
      <dl>
        <dt>文件数</dt>
        <dd>{totalFiles === null ? "待统计" : totalFiles.toLocaleString()}</dd>
        <dt>大小</dt>
        <dd>{totalBytes === null ? "待统计" : formatBytes(totalBytes)}</dd>
        <dt>字节数</dt>
        <dd>{totalBytes === null ? "待统计" : totalBytes.toLocaleString()}</dd>
        <dt>创建</dt>
        <dd>{activeJob ? formatDate(activeJob.created_at) : "待任务创建"}</dd>
        <dt>修改</dt>
        <dd>{activeJob?.finished_at ? formatDate(activeJob.finished_at) : activeJob ? "运行中" : "待任务创建"}</dd>
      </dl>
      <small>
        {activeJob
          ? "正在查看选中的拷贝校验任务。点击任务区空白处可恢复选择面板。"
          : kind === "source"
            ? "可添加多个源文件夹，创建任务时会合并统计并复制全部内容。"
            : "可添加多个目标文件夹，每个目标会创建一份完整拷贝任务。"}
      </small>
    </section>
  );
}
