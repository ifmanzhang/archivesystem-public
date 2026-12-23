import { AlertTriangle, ChevronDown, ChevronUp, Copy, GitBranch, Image as ImageIcon, Loader2, Map as MapIcon, RotateCcw, Rows3, WandSparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Asset } from "../../../types";
import type {
  ImageClusterGroupPage,
  ImageClusterJob,
  ImageClusterNode,
  ImageClusterResult,
  ImageClusterTightness,
} from "../models";
import { formatDate } from "../../../utils/formatting";
import { imageClusterPhaseLabel, imageClusterProgressText } from "../utils/formatting";
import { ClusterGroupCard, ClusterNodeTile, ClusterPagination } from "./cluster-graph/ClusterGroupCard";
import { ClusterScene3D } from "./cluster-graph/ClusterScene3D";
import { formatCount } from "./cluster-graph/clusterGraphFormatting";

type ClusterGraphViewProps = {
  result: ImageClusterResult | null;
  job: ImageClusterJob | null;
  busy: boolean;
  error: string;
  tightness: ImageClusterTightness;
  expandedClusterIds: string[];
  clusterPages: Record<string, ImageClusterGroupPage>;
  singletonPage: ImageClusterGroupPage | null;
  selectedClusterId: string | null;
  onTightnessChange: (tightness: ImageClusterTightness) => void;
  onRefresh: () => void;
  onBackToGrid: () => void;
  onOpenAsset: (asset: Asset) => void;
  onLoadClusterPage: (clusterId: string, page?: number, pageSize?: number) => void;
  onLoadSingletonPage: (page?: number, pageSize?: number) => void;
  onToggleCluster: (clusterId: string) => void;
  onSelectCluster: (clusterId: string | null) => void;
  onBackfillMissingVectors: () => void;
  initialDisplayMode?: ClusterGraphDisplayMode;
};

const TIGHTNESS_OPTIONS: Array<{ value: ImageClusterTightness; label: string; hint: string }> = [
  { value: "strict", label: "严格", hint: "只保留高度相似的图片组" },
  { value: "standard", label: "标准", hint: "适合日常照片归组" },
  { value: "loose", label: "宽松", hint: "把更多相似图片放在一起" },
];
type ClusterGraphDisplayMode = "groups" | "map";

function Stat({ label, value, emphasis }: { label: string; value: string; emphasis?: "warning" }) {
  return (
    <div className={emphasis ? `cluster-stat ${emphasis}` : "cluster-stat"}>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

export function ClusterGraphView({
  result,
  job,
  busy,
  error,
  tightness,
  expandedClusterIds,
  clusterPages,
  singletonPage,
  selectedClusterId,
  onTightnessChange,
  onRefresh,
  onBackToGrid,
  onOpenAsset,
  onLoadClusterPage,
  onLoadSingletonPage,
  onToggleCluster,
  onSelectCluster,
  onBackfillMissingVectors,
  initialDisplayMode = "groups",
}: ClusterGraphViewProps) {
  const [singletonsOpen, setSingletonsOpen] = useState(false);
  const [copiedClusterId, setCopiedClusterId] = useState<string | null>(null);
  const [copiedPathCount, setCopiedPathCount] = useState(0);
  const [copiedScopeLabel, setCopiedScopeLabel] = useState("路径");
  const [copyError, setCopyError] = useState("");
  const [displayMode, setDisplayMode] = useState<ClusterGraphDisplayMode>(initialDisplayMode);
  const copiedResetTimerRef = useRef<number | null>(null);
  const activeJob = result?.job || job;
  const activeJobId = activeJob?.job_id || "";
  const jobFailed = activeJob?.status === "failed";
  const showCompletedResult = !busy && !jobFailed;
  const missingVectors = result?.missing_vectors ?? activeJob?.missing_vectors ?? 0;
  const vectorImages = result?.vector_images ?? activeJob?.vector_images ?? 0;
  const totalImages = result?.total_images ?? activeJob?.total_images ?? 0;
  const pendingResultStats = busy && !jobFailed;
  const clusterCountText = pendingResultStats ? "计算中" : formatCount(result?.cluster_count ?? activeJob?.cluster_count);
  const singletonCountText = pendingResultStats ? "计算中" : formatCount(result?.singleton_images ?? activeJob?.singleton_images);
  const vectorParticipationSummary =
    missingVectors > 0 && totalImages > 0
      ? `本次实际参与 ${formatCount(vectorImages)} / ${formatCount(totalImages)} 张；补齐向量后可把剩余 ${formatCount(missingVectors)} 张纳入下一次分析。`
      : "";
  const visibleSingletonNodes = singletonPage?.nodes || result?.singletons.preview_nodes || [];
  const singletonCopyTitle = `复制当前页 ${formatCount(visibleSingletonNodes.length)} 条未成簇路径`;
  const hasMapLayout = Boolean(result?.map_nodes?.length);
  const mapViewLabel = hasMapLayout ? "切换到三维聚类空间" : "三维聚类空间不可用：当前结果没有三维坐标，请重新分析生成空间布局";

  useEffect(
    () => () => {
      if (copiedResetTimerRef.current !== null) {
        window.clearTimeout(copiedResetTimerRef.current);
      }
    },
    [],
  );

  useEffect(() => {
    setCopyError("");
    setCopiedClusterId(null);
    setCopiedPathCount(0);
    setCopiedScopeLabel("路径");
    setDisplayMode(initialDisplayMode === "map" && hasMapLayout ? "map" : "groups");
  }, [activeJobId, hasMapLayout, initialDisplayMode]);

  useEffect(() => {
    if (displayMode === "map" && !hasMapLayout) {
      setDisplayMode("groups");
    }
  }, [displayMode, hasMapLayout]);

  function resetCopiedPathFeedback() {
    if (copiedResetTimerRef.current !== null) {
      window.clearTimeout(copiedResetTimerRef.current);
      copiedResetTimerRef.current = null;
    }
    setCopiedClusterId(null);
    setCopiedPathCount(0);
    setCopiedScopeLabel("路径");
  }

  async function copyVisibleClusterPaths(clusterId: string, nodes: ImageClusterNode[], scopeLabel = "路径") {
    const paths = nodes.map((node) => node.asset.relative_path).filter(Boolean);
    if (!paths.length) return;
    const text = paths.join("\n");
    if (!window.navigator.clipboard?.writeText) {
      resetCopiedPathFeedback();
      setCopyError("当前环境不能访问剪贴板，无法复制路径。");
      return;
    }
    try {
      await window.navigator.clipboard.writeText(text);
    } catch {
      resetCopiedPathFeedback();
      setCopyError("复制路径失败，请稍后重试。");
      return;
    }
    setCopyError("");
    setCopiedClusterId(clusterId);
    setCopiedPathCount(paths.length);
    setCopiedScopeLabel(scopeLabel);
    if (copiedResetTimerRef.current !== null) {
      window.clearTimeout(copiedResetTimerRef.current);
    }
    copiedResetTimerRef.current = window.setTimeout(() => {
      setCopiedClusterId((current) => (current === clusterId ? null : current));
      setCopiedPathCount(0);
      setCopiedScopeLabel("路径");
      copiedResetTimerRef.current = null;
    }, 1600);
  }
  const openSingletonAsset = (asset: Asset) => {
    onSelectCluster(null);
    onOpenAsset(asset);
  };

  return (
    <div className="cluster-graph-viewport" data-testid="cluster-graph-view">
      <section className="cluster-graph-toolbar" aria-label="聚类图谱控制">
        <div>
          <h2>
            <GitBranch size={18} />
            聚类图谱
          </h2>
          <p>{result?.scope_label || "按当前图库范围聚合视觉相似的图片；本功能只读，不移动、不删除、不改标签。"}</p>
          {result?.generated_at && <p className="cluster-generated-at">生成时间 {formatDate(result.generated_at)}</p>}
        </div>
        <div className="cluster-graph-actions">
          {showCompletedResult && result && (
            <div className="segmented-control cluster-view-control" aria-label="聚类视图">
              <button className={displayMode === "groups" ? "active" : ""} aria-pressed={displayMode === "groups"} onClick={() => setDisplayMode("groups")}>
                <GitBranch size={15} />
                分组图谱
              </button>
              <button
                className={displayMode === "map" ? "active" : ""}
                aria-pressed={displayMode === "map"}
                onClick={() => setDisplayMode("map")}
                disabled={!hasMapLayout}
                title={mapViewLabel}
                aria-label={mapViewLabel}
              >
                <MapIcon size={15} />
                三维空间
              </button>
            </div>
          )}
          <div className="segmented-control cluster-tightness-control" aria-label="聚类松紧">
            {TIGHTNESS_OPTIONS.map((option) => (
              <button
                key={option.value}
                className={tightness === option.value ? "active" : ""}
                title={option.hint}
                aria-pressed={tightness === option.value}
                onClick={() => onTightnessChange(option.value)}
                disabled={busy || tightness === option.value}
              >
                {option.label}
              </button>
            ))}
          </div>
          <button onClick={onRefresh} disabled={busy}>
            <RotateCcw size={15} />
            重新分析
          </button>
          <button onClick={onBackToGrid}>
            <Rows3 size={15} />
            返回网格
          </button>
        </div>
      </section>

      {error && (
        <div className="cluster-notice error" role="alert">
          {error}
        </div>
      )}
      {copyError && (
        <div className="cluster-notice warning" role="alert">
          <AlertTriangle size={18} />
          <span>{copyError}</span>
        </div>
      )}
      {copiedClusterId && (
        <span className="cluster-visually-hidden" role="status" aria-live="polite">
          已复制 {formatCount(copiedPathCount)} 条{copiedScopeLabel}。
        </span>
      )}

      {showCompletedResult && result?.stale && (
        <section className="cluster-notice warning">
          <AlertTriangle size={18} />
          <div>
            <strong>聚类结果可能已过期</strong>
            <span>这个临时结果已超过 24 小时；如当前目录或筛选有变化，建议重新分析。</span>
            {result.generated_at && <span>过期结果生成时间：{formatDate(result.generated_at)}</span>}
            <span>重新分析只会重新计算图谱，不会移动、删除或标记任何素材。</span>
          </div>
          <button onClick={onRefresh} disabled={busy}>
            <RotateCcw size={15} />
            重新分析
          </button>
        </section>
      )}

      {showCompletedResult && !!result?.warnings?.length && (
        <section className="cluster-notice warning">
          <AlertTriangle size={18} />
          <div>
            <strong>聚类提示</strong>
            <span>{formatCount(result.warnings.length)} 条</span>
            <ul className="cluster-warning-list">
              {result.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          </div>
        </section>
      )}

      {showCompletedResult && result && result.clusters.length > 0 && !hasMapLayout && (
        <section className="cluster-notice">
          <MapIcon size={18} />
          <div>
            <strong>三维聚类空间暂不可用</strong>
            <span>当前结果没有三维坐标；分组图谱仍可查看相似簇、展开成员和打开图片。</span>
            <span>如需要三维视图，请按当前设置重新分析以生成空间布局。</span>
          </div>
        </section>
      )}

      <section className="cluster-stats" aria-label="聚类统计">
        <Stat label="图片总数" value={formatCount(result?.total_images ?? activeJob?.total_images)} />
        <Stat label="参与聚类" value={formatCount(vectorImages)} />
        <Stat label="相似簇" value={clusterCountText} />
        <Stat label="未成簇" value={singletonCountText} />
        <Stat label="缺向量" value={formatCount(missingVectors)} emphasis={missingVectors > 0 ? "warning" : undefined} />
      </section>

      {busy && (
        <section className="cluster-running" role="status" aria-live="polite">
          <Loader2 size={20} />
          <div>
            <strong>{imageClusterPhaseLabel(activeJob)}</strong>
            <span>{imageClusterProgressText(activeJob)}</span>
          </div>
        </section>
      )}

      {showCompletedResult && missingVectors > 0 && vectorImages > 0 && (
        <section className="cluster-notice">
          <div>
            <strong>有 {formatCount(missingVectors)} 张图片缺少向量</strong>
            <span>缺向量的图片未参与本次聚类。可以先生成当前范围缺失向量，再重新分析。</span>
            <span>生成缺失向量只会补建索引向量，不会移动、删除或标记素材。</span>
            {vectorParticipationSummary && <span>{vectorParticipationSummary}</span>}
          </div>
          <button onClick={onBackfillMissingVectors}>
            <WandSparkles size={15} />
            生成缺失向量
          </button>
        </section>
      )}

      {!busy && jobFailed && (
        <section className="cluster-empty">
          <AlertTriangle size={34} />
          <strong>聚类分析失败</strong>
          <span>请查看上方错误提示，调整范围或重新分析。</span>
          <button onClick={onRefresh}>
            <RotateCcw size={15} />
            重新分析
          </button>
        </section>
      )}

      {!busy && !jobFailed && !result && (
        <section className="cluster-empty">
          <ImageIcon size={34} />
          <strong>尚未生成聚类图谱</strong>
          <span>点击“重新分析”或顶部“聚类图谱”，系统会按当前目录、筛选或搜索结果运行只读聚类。</span>
          <button onClick={onRefresh}>
            <GitBranch size={15} />
            开始分析
          </button>
        </section>
      )}

      {showCompletedResult && result && result.total_images === 0 && (
        <section className="cluster-empty">
          <ImageIcon size={34} />
          <strong>当前范围没有图像素材</strong>
          <span>聚类图谱只分析图片；请切换到包含图片的目录、筛选结果或搜索结果。</span>
        </section>
      )}

      {showCompletedResult && result && result.total_images > 0 && result.vector_images === 0 && (
        <section className="cluster-empty">
          <WandSparkles size={34} />
          <strong>当前范围没有可用于聚类的图像向量</strong>
          <span>缺向量的图片不会参与聚类。生成缺失向量后，再重新分析即可看到相似簇。</span>
          <span>生成缺失向量只会补建索引向量，不会移动、删除或标记素材。</span>
          {vectorParticipationSummary && <span>{vectorParticipationSummary}</span>}
          <button onClick={onBackfillMissingVectors}>
            <WandSparkles size={15} />
            生成缺失向量
          </button>
        </section>
      )}

      {showCompletedResult && result && result.clusters.length === 0 && result.vector_images > 0 && (displayMode === "groups" || !hasMapLayout) && (
        <section className="cluster-empty">
          <GitBranch size={34} />
          <strong>没有达到相似阈值的图片组</strong>
          <span>
            {tightness === "loose"
              ? "宽松模式下仍没有达到相似阈值的图片组；可以换一个目录、筛选结果或搜索结果再分析。"
              : "可以尝试切换到“宽松”，让更多视觉相近的图片聚在一起。"}
          </span>
          {hasMapLayout && <span>三维空间仍可查看这些参与图片在相似空间中的位置与深度分布。</span>}
          {hasMapLayout && (
            <button onClick={() => setDisplayMode("map")}>
              <MapIcon size={15} />
              查看三维空间
            </button>
          )}
          {tightness !== "loose" && (
            <button onClick={() => onTightnessChange("loose")} disabled={busy}>
              切换到宽松
            </button>
          )}
        </section>
      )}

      {showCompletedResult && result && displayMode === "map" && (result.map_nodes?.length || 0) > 0 && (
          <ClusterScene3D result={result} selectedClusterId={selectedClusterId} onSelectCluster={onSelectCluster} onOpenAsset={onOpenAsset} />
      )}

      {showCompletedResult && result && displayMode === "groups" && result.clusters.length > 0 && (
        <section className="cluster-list" aria-label="相似簇">
          {result.clusters.map((group, index) => (
            <ClusterGroupCard
              key={group.cluster_id}
              group={group}
              index={index}
              expanded={expandedClusterIds.includes(group.cluster_id)}
              selected={selectedClusterId === group.cluster_id}
              page={clusterPages[group.cluster_id]}
              onToggle={() => {
                onSelectCluster(group.cluster_id);
                if (!expandedClusterIds.includes(group.cluster_id) && !clusterPages[group.cluster_id]) {
                  onLoadClusterPage(group.cluster_id, 1, 80);
                }
                onToggleCluster(group.cluster_id);
              }}
              onSelect={() => onSelectCluster(group.cluster_id)}
              onOpenAsset={onOpenAsset}
              onLoadPage={(page) => onLoadClusterPage(group.cluster_id, page, 80)}
              onCopyVisiblePaths={(nodes, scopeLabel) => void copyVisibleClusterPaths(group.cluster_id, nodes, scopeLabel)}
              copied={copiedClusterId === group.cluster_id}
            />
          ))}
        </section>
      )}

      {showCompletedResult && result && displayMode === "groups" && result.singletons.count > 0 && (
        <section className="cluster-singletons">
          <button
            className="cluster-section-toggle"
            onClick={() => {
              const nextOpen = !singletonsOpen;
              setSingletonsOpen(nextOpen);
              if (nextOpen && !singletonPage) {
                onLoadSingletonPage(1, 80);
              }
            }}
          >
            {singletonsOpen ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
            未成簇
            <span>{formatCount(result.singletons.count)} 张</span>
          </button>
          {singletonsOpen && (
            <>
              <p className="cluster-singletons-note muted">未成簇表示当前阈值下没有并入相似簇的图片；这里只读展示，不移动、不删除、不标记素材。</p>
              <div className="cluster-singletons-actions">
                <button
                  onClick={() => void copyVisibleClusterPaths("singletons", visibleSingletonNodes, "当前页未成簇路径")}
                  disabled={!visibleSingletonNodes.length}
                  title={singletonCopyTitle}
                  aria-label={copiedClusterId === "singletons" ? "未成簇，已复制当前页路径" : "未成簇，复制当前页路径"}
                >
                  <Copy size={16} />
                  {copiedClusterId === "singletons" ? "已复制" : "复制当前页路径"}
                </button>
              </div>
              <div className="cluster-node-grid compact">
                {visibleSingletonNodes.map((node) => (
                  <ClusterNodeTile key={node.asset.asset_id} node={node} onOpenAsset={openSingletonAsset} compact />
                ))}
              </div>
              {singletonPage && singletonPage.total > singletonPage.page_size && (
                <ClusterPagination
                  label="未成簇"
                  page={singletonPage.page}
                  pageSize={singletonPage.page_size}
                  total={singletonPage.total}
                  onLoadPage={(page) => onLoadSingletonPage(page, singletonPage.page_size)}
                />
              )}
            </>
          )}
        </section>
      )}
    </div>
  );
}
