import { useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, FileQuestion, RefreshCw } from "lucide-react";
import { importPreflightApi } from "../api";
import type { ImportPreflightGroup, ImportPreflightItemSample, ImportPreflightPlan } from "../types";
import { formatBytes, formatDate } from "../utils/formatting";
import { IMPORT_PREFLIGHT_CATEGORY_ORDER, defaultImportPreflightCategory, formatImportPreflightCount, importPreflightGroupFor } from "./importPreflightViewModel";
import { RawPlaceholder, VideoPlaceholder } from "./MediaPlaceholders";

const DIRECT_PREVIEW_FORMATS = new Set(["jpg", "jpeg", "png", "webp", "gif", "avif", "bmp"]);
const RAW_PREVIEW_FORMATS = new Set(["arw", "srf", "sr2", "dng", "cr2", "cr3", "nef", "raf", "orf", "rw2", "rwl", "pef", "srw"]);

type ImportPreflightPanelProps = {
  plan: ImportPreflightPlan;
  updateChangedFiles: boolean | null;
  setUpdateChangedFiles: (value: boolean) => void;
  onRegenerate: () => void;
  loading: boolean;
};

export function ImportPreflightPanel({ plan, updateChangedFiles, setUpdateChangedFiles, onRegenerate, loading }: ImportPreflightPanelProps) {
  const changed = importPreflightGroupFor(plan, "changed");
  const [activeCategory, setActiveCategory] = useState(() => defaultImportPreflightCategory(plan));
  const [loadedGroups, setLoadedGroups] = useState<Record<string, ImportPreflightGroup>>({});
  const [loadingGroup, setLoadingGroup] = useState(false);
  const activeGroup = loadedGroups[activeCategory] || importPreflightGroupFor(plan, activeCategory);
  const hasMoreActiveItems = activeGroup.samples.length < activeGroup.items;
  useEffect(() => {
    setActiveCategory(defaultImportPreflightCategory(plan));
    setLoadedGroups({});
  }, [plan.plan_id]);
  async function loadGroup(category: string, offset: number) {
    setLoadingGroup(true);
    try {
      const nextGroup = await importPreflightApi.groupItems(plan.plan_id, category, offset, 80);
      setLoadedGroups((current) => {
        const existing = offset > 0 ? current[category] || importPreflightGroupFor(plan, category) : null;
        return {
          ...current,
          [category]: existing ? { ...nextGroup, samples: [...existing.samples, ...nextGroup.samples] } : nextGroup,
        };
      });
    } finally {
      setLoadingGroup(false);
    }
  }

  return (
    <section className="import-preflight-panel">
      <header className="import-preflight-header">
        <div>
          <div className="import-preflight-title-row">
            <span>导入预检</span>
            <small>计划有效至 {formatDate(plan.expires_at)}</small>
          </div>
          <strong>{plan.root_path}</strong>
        </div>
        <button onClick={onRegenerate} disabled={loading}>
          <RefreshCw size={15} />
          {loading ? "重新扫描中" : "重新预检"}
        </button>
      </header>

      <div className="import-preflight-summary" role="tablist" aria-label="导入预检分类">
        {IMPORT_PREFLIGHT_CATEGORY_ORDER.map((category) => {
          const group = importPreflightGroupFor(plan, category);
          return <Metric key={category} group={group} selected={activeCategory === category} onSelect={() => setActiveCategory(category)} />;
        })}
      </div>

      {changed.items > 0 && (
        <section className="import-preflight-decision">
          <div>
            <AlertTriangle size={16} />
            <strong>发现同一路径已变化的文件</strong>
            <span>必须选择是否更新，才会执行导入。</span>
          </div>
          <div className="segmented">
            <button className={updateChangedFiles === true ? "active" : ""} onClick={() => setUpdateChangedFiles(true)}>
              更新这些文件
            </button>
            <button className={updateChangedFiles === false ? "active" : ""} onClick={() => setUpdateChangedFiles(false)}>
              保持现状
            </button>
          </div>
        </section>
      )}

      <section className="import-preflight-browser">
        <header>
          <strong>{activeGroup.label}</strong>
          <span>
            {formatImportPreflightCount(activeGroup.items)} 项 / {formatBytes(activeGroup.bytes)}
          </span>
        </header>
        {activeGroup.samples.length ? (
          <div className="import-preflight-file-grid">
            {activeGroup.samples.map((sample) => (
              <PreflightTile key={sample.item_id} sample={sample} category={activeGroup.category} />
            ))}
          </div>
        ) : (
          <p className="empty-state compact">没有这一类文件。</p>
        )}
        {hasMoreActiveItems && (
          <button className="import-preflight-load-more" onClick={() => void loadGroup(activeCategory, activeGroup.samples.length)} disabled={loadingGroup}>
            {loadingGroup ? "加载中" : "加载更多"}
          </button>
        )}
      </section>
    </section>
  );
}

export function ImportPreflightRightRail({
  plan,
  updateChangedFiles,
  importExecuting,
  onExecute,
}: {
  plan: ImportPreflightPlan;
  updateChangedFiles: boolean | null;
  importExecuting: boolean;
  onExecute: () => void;
}) {
  const changed = importPreflightGroupFor(plan, "changed");
  const newFiles = importPreflightGroupFor(plan, "new");
  const importCount = newFiles.items + (updateChangedFiles ? changed.items : 0);
  const disabled = importExecuting || plan.status !== "pending" || (changed.items > 0 && updateChangedFiles === null) || importCount === 0;
  return (
    <div className="right-panel-content import-preflight-rail">
      <section>
        <FileQuestion size={15} />
        <strong>导入计划</strong>
        <span>{plan.status === "pending" ? "待确认" : plan.status}</span>
      </section>
      <div className="import-preflight-metrics">
        <div>
          <span>将导入</span>
          <strong>{formatImportPreflightCount(importCount)} 项</strong>
        </div>
        <div>
          <span>新增</span>
          <strong>{formatImportPreflightCount(newFiles.items)} 项</strong>
        </div>
        <div>
          <span>更新</span>
          <strong>{updateChangedFiles ? formatImportPreflightCount(changed.items) : "0"} 项</strong>
        </div>
        <div>
          <span>JPG/JPEG</span>
          <strong>{plan.include_jpegs ? "导入" : "不导入"}</strong>
        </div>
      </div>
      {changed.items > 0 && updateChangedFiles === null && <p className="muted">请先在中间区域选择是否更新变化文件。</p>}
      <button className="danger" onClick={onExecute} disabled={disabled}>
        <CheckCircle2 size={16} />
        {importExecuting ? "执行中" : updateChangedFiles ? "导入新增并更新" : "只导入新增"}
      </button>
    </div>
  );
}

function Metric({ group, selected, onSelect }: { group: ImportPreflightGroup; selected: boolean; onSelect: () => void }) {
  return (
    <button className={selected ? "import-preflight-metric selected" : "import-preflight-metric"} onClick={onSelect} role="tab" aria-selected={selected}>
      <span>{group.label}</span>
      <div>
        <strong>{formatImportPreflightCount(group.items)} 项</strong>
        <small>{formatBytes(group.bytes)}</small>
      </div>
    </button>
  );
}

function PreflightTile({ sample, category }: { sample: ImportPreflightItemSample; category: string }) {
  return (
    <article className="asset-tile import-preflight-tile" title={sample.absolute_path || sample.source_relative_path}>
      <div className="thumb-button import-preflight-thumb">
        <PreflightPreview sample={sample} />
      </div>
      <div className="asset-meta">
        <strong>{sample.source_relative_path || sample.file_name}</strong>
        <span>
          {(sample.file_format || "file").toUpperCase()} · {formatBytes(sample.size_bytes)}
        </span>
        <span>{sample.match_relative_path ? `匹配：${sample.match_root_name ? `${sample.match_root_name} / ` : ""}${sample.match_relative_path}` : sample.reason || categoryHint(category)}</span>
      </div>
    </article>
  );
}

function PreflightPreview({ sample }: { sample: ImportPreflightItemSample }) {
  const [failed, setFailed] = useState(false);
  const [visible, setVisible] = useState(() => !supportsIntersectionObserver());
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const format = (sample.file_format || "").toLowerCase();
  const canPreview = DIRECT_PREVIEW_FORMATS.has(format) || RAW_PREVIEW_FORMATS.has(format);
  useEffect(() => {
    if (!canPreview || visible || !supportsIntersectionObserver()) return;
    const node = viewportRef.current;
    if (!node) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setVisible(true);
          observer.disconnect();
        }
      },
      { rootMargin: "160px" },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [canPreview, visible, sample.item_id]);
  if (sample.media_type === "video") return <VideoPlaceholder format={sample.file_format || ""} />;
  if (sample.media_type !== "image" || failed || !canPreview) return <RawPlaceholder format={sample.file_format || ""} />;
  return (
    <div className="import-preflight-lazy-preview" ref={viewportRef}>
      {visible ? (
        <img loading="lazy" src={`${importPreflightApi.itemPreviewUrl(sample.item_id)}?v=${sample.size_bytes}`} alt="" onError={() => setFailed(true)} />
      ) : (
        <RawPlaceholder format={sample.file_format || ""} />
      )}
    </div>
  );
}

function categoryHint(category: string) {
  if (category === "new") return "确认后会导入";
  if (category === "changed") return "等待用户决定是否更新";
  if (category === "existing") return "已在库中，跳过";
  if (category === "duplicate") return "判定为重复，跳过";
  return "不会导入";
}

function supportsIntersectionObserver() {
  return typeof window !== "undefined" && "IntersectionObserver" in window;
}
