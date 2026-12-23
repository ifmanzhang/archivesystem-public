import { ChevronDown, ChevronUp, Copy } from "lucide-react";
import type { MouseEvent } from "react";
import type { Asset } from "../../../../types";
import type { ImageClusterGroup, ImageClusterGroupPage, ImageClusterNode } from "../../models";
import { assetTitle } from "../../../../utils/gallery";
import { imageClusterPreviewFormatDistribution, imageClusterPreviewFormats } from "../../utils/formatting";
import { ThumbnailPreview } from "../../../../components/ThumbnailPreview";
import { COLLAPSED_CLUSTER_NODE_LIMIT, formatCount, formatPercent } from "./clusterGraphFormatting";

export function ClusterGroupCard({
  group,
  index,
  expanded,
  selected,
  page,
  onToggle,
  onSelect,
  onOpenAsset,
  onLoadPage,
  onCopyVisiblePaths,
  copied,
}: {
  group: ImageClusterGroup;
  index: number;
  expanded: boolean;
  selected: boolean;
  page?: ImageClusterGroupPage;
  onToggle: () => void;
  onSelect: () => void;
  onOpenAsset: (asset: Asset) => void;
  onLoadPage: (page: number) => void;
  onCopyVisiblePaths: (nodes: ImageClusterNode[], scopeLabel: string) => void;
  copied: boolean;
}) {
  const allNodes = sortClusterNodes(expanded && page ? page.nodes : group.preview_nodes);
  const nodes = expanded ? allNodes : allNodes.slice(0, COLLAPSED_CLUSTER_NODE_LIMIT);
  const hiddenNodeCount = expanded ? 0 : Math.max(0, group.size - nodes.length);
  const currentPage = page?.page || 1;
  const formats = imageClusterPreviewFormatDistribution(group) || imageClusterPreviewFormats(group);
  const badges = clusterStatusBadges(group);
  const label = group.label || `簇 ${index + 1}`;
  const copyTitle = expanded
    ? "复制当前页可见路径"
    : hiddenNodeCount > 0
      ? `折叠状态只复制当前预览的 ${formatCount(nodes.length)} 条路径；展开后可复制当前页。`
      : "复制当前可见路径";
  const copyScopeLabel = expanded ? "当前页路径" : hiddenNodeCount > 0 ? "预览路径" : "路径";
  const copyButtonLabel = copied ? "已复制" : `复制${copyScopeLabel}`;
  const copyVisiblePaths = (event: MouseEvent<HTMLButtonElement>) => {
    event.stopPropagation();
    onCopyVisiblePaths(nodes, copyScopeLabel);
  };
  const toggleExpanded = (event: MouseEvent<HTMLButtonElement>) => {
    event.stopPropagation();
    onToggle();
  };
  const openAssetFromCluster = (asset: Asset) => {
    onSelect();
    onOpenAsset(asset);
  };

  return (
    <article className={selected ? "cluster-card selected" : "cluster-card"}>
      <header className="cluster-card-header">
        <button
          className="cluster-card-select"
          onClick={onSelect}
          aria-pressed={selected}
          aria-label={`${label}，${formatCount(group.size)} 张，选择此簇`}
        >
          <span className="cluster-card-select-title">{label}</span>
          <span>
            {formatCount(group.size)} 张
            {group.average_similarity !== null && group.average_similarity !== undefined ? ` · 平均相似 ${formatPercent(group.average_similarity)}` : ""}
            {group.max_similarity !== null && group.max_similarity !== undefined ? ` · 最高 ${formatPercent(group.max_similarity)}` : ""}
          </span>
          {formats && <span className="cluster-card-format">预览格式 {formats}</span>}
          {badges.length > 0 && (
            <span className="cluster-card-badges">
              {badges.map((badge) => (
                <em key={badge}>{badge}</em>
              ))}
            </span>
          )}
        </button>
        <div className="cluster-card-actions">
          <button
            onClick={copyVisiblePaths}
            disabled={!nodes.length}
            title={copyTitle}
            aria-label={copied ? `${label}，已复制${copyScopeLabel}` : `${label}，复制${copyScopeLabel}`}
          >
            <Copy size={16} />
            {copyButtonLabel}
          </button>
          <button onClick={toggleExpanded}>
            {expanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
            {expanded ? "收起此簇" : "展开此簇"}
          </button>
        </div>
      </header>

      <p className="cluster-card-representative-note">代表图是当前簇中最接近加权中心的图片，仅用于快速识别这一组。</p>

      <div className="cluster-node-grid">
        {nodes.map((node) => (
          <ClusterNodeTile key={node.asset.asset_id} node={node} onOpenAsset={openAssetFromCluster} />
        ))}
      </div>
      {hiddenNodeCount > 0 && <p className="cluster-card-more">当前只显示预览缩略图；还有 {formatCount(hiddenNodeCount)} 张，展开此簇查看。</p>}

      <ClusterEdgeSummary group={group} />

      {expanded && page && page.total > page.page_size && (
        <ClusterPagination label={label} page={currentPage} pageSize={page.page_size} total={page.total} onLoadPage={onLoadPage} />
      )}
    </article>
  );
}

export function ClusterPagination({
  label,
  page,
  pageSize,
  total,
  onLoadPage,
}: {
  label: string;
  page: number;
  pageSize: number;
  total: number;
  onLoadPage: (page: number) => void;
}) {
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const previousPage = Math.max(1, page - 1);
  const nextPage = Math.min(totalPages, page + 1);
  const previousPageDescription = page <= 1 ? "已是第一页" : describeClusterPage(previousPage, pageSize, total);
  const nextPageDescription = page >= totalPages ? "已是最后一页" : describeClusterPage(nextPage, pageSize, total);
  return (
    <footer className="cluster-pagination">
      <span>
        第 {page} / {totalPages} 页 · {clusterPageRangeLabel(page, pageSize, total)}
      </span>
      <div>
        <button
          onClick={() => onLoadPage(previousPage)}
          disabled={page <= 1}
          title={previousPageDescription}
          aria-label={`${label}，上一页，${previousPageDescription}`}
        >
          上一页
        </button>
        <button
          onClick={() => onLoadPage(nextPage)}
          disabled={page >= totalPages}
          title={nextPageDescription}
          aria-label={`${label}，下一页，${nextPageDescription}`}
        >
          下一页
        </button>
      </div>
    </footer>
  );
}

function clusterPageRangeLabel(page: number, pageSize: number, total: number) {
  const start = total > 0 ? (page - 1) * pageSize + 1 : 0;
  const end = Math.min(total, page * pageSize);
  return `${formatCount(start)}-${formatCount(end)} / ${formatCount(total)} 张`;
}

function describeClusterPage(page: number, pageSize: number, total: number) {
  return `查看第 ${page} 页（${clusterPageRangeLabel(page, pageSize, total)}）`;
}

export function ClusterNodeTile({
  node,
  onOpenAsset,
  compact = false,
}: {
  node: ImageClusterNode;
  onOpenAsset: (asset: Asset) => void;
  compact?: boolean;
}) {
  const roleLabel = node.role === "representative" ? "代表图" : node.role === "singleton" ? "未成簇" : "成员";
  const similarityLabel =
    node.similarity_to_representative !== null && node.similarity_to_representative !== undefined
      ? `，相似度 ${formatPercent(node.similarity_to_representative)}`
      : "";
  return (
    <button
      className={compact ? "cluster-node compact" : "cluster-node"}
      onClick={() => onOpenAsset(node.asset)}
      title={node.asset.relative_path}
      aria-label={`打开 ${assetTitle(node.asset)}，${roleLabel}${similarityLabel}`}
    >
      <span className="cluster-node-thumb">
        <ThumbnailPreview asset={node.asset} />
      </span>
      <span className="cluster-node-meta">
        <strong>{assetTitle(node.asset)}</strong>
        <span>
          {roleLabel}
          {similarityLabel ? ` · ${formatPercent(node.similarity_to_representative || 0)}` : ""}
        </span>
      </span>
    </button>
  );
}

function ClusterEdgeSummary({ group }: { group: ImageClusterGroup }) {
  if (!group.preview_edges.length) {
    return (
      <div className="cluster-edge-summary">
        <div className="cluster-edge-summary-label">
          <span>相似连接</span>
          <small>当前簇内部最强关系摘要</small>
        </div>
        <strong>{formatCount(group.edge_count)} 条</strong>
      </div>
    );
  }
  return (
    <div className="cluster-edge-summary" aria-label="图谱相似连接">
      <div className="cluster-edge-summary-label">
        <span>相似连接</span>
        <small>当前簇内部最强关系摘要</small>
      </div>
      <div>
        {group.preview_edges.slice(0, 5).map((edge) => (
          <strong key={`${edge.source_asset_id}-${edge.target_asset_id}`}>{formatPercent(edge.similarity)}</strong>
        ))}
        {group.edge_count > group.preview_edges.length && <em>+{group.edge_count - group.preview_edges.length}</em>}
      </div>
    </div>
  );
}

function sortClusterNodes(nodes: ImageClusterNode[]) {
  return [...nodes].sort((left, right) => {
    const roleDelta = clusterNodeRoleRank(left) - clusterNodeRoleRank(right);
    if (roleDelta !== 0) return roleDelta;
    const similarityDelta = clusterNodeSimilarity(right) - clusterNodeSimilarity(left);
    if (similarityDelta !== 0) return similarityDelta;
    return assetTitle(left.asset).localeCompare(assetTitle(right.asset), "zh-Hans-CN", { numeric: true });
  });
}

function clusterNodeRoleRank(node: ImageClusterNode) {
  if (node.role === "representative") return 0;
  if (node.role === "member") return 1;
  return 2;
}

function clusterNodeSimilarity(node: ImageClusterNode) {
  return typeof node.similarity_to_representative === "number" ? node.similarity_to_representative : Number.NEGATIVE_INFINITY;
}

function clusterStatusBadges(group: ImageClusterGroup) {
  const badges: string[] = [];
  if (group.status === "ignored") badges.push("已忽略");
  if (group.status === "fixed") badges.push("已固定");
  if (group.status === "saved") badges.push("已收藏");
  if (group.reviewed) badges.push("已复核");
  return badges;
}
