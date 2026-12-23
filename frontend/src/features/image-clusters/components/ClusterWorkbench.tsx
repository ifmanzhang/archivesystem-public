import {
  BookmarkPlus,
  Check,
  CheckSquare,
  EyeOff,
  Filter,
  Info,
  Lock,
  Map as MapIcon,
  RotateCcw,
  Square,
  Tags,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState, type ComponentProps } from "react";
import type { BulkTagMode } from "../../../types";
import type {
  ImageClusterExplanation,
  ImageClusterGroup,
  ImageClusterGroupStatus,
  ImageClusterResult,
} from "../models";
import { assetTitle } from "../../../utils/gallery";
import { useImageClusterActions } from "../hooks/useImageClusterActions";
import { useImageClusterExplanation } from "../hooks/useImageClusterExplanation";
import { useImageClusterSelection } from "../hooks/useImageClusterSelection";
import { ClusterGraphView } from "./ClusterGraphView";
import { ClusterScene3D } from "./cluster-graph/ClusterScene3D";
import { ThumbnailPreview } from "../../../components/ThumbnailPreview";
import { formatCount, formatPercent } from "./cluster-graph/clusterGraphFormatting";

type ClusterWorkbenchProps = ComponentProps<typeof ClusterGraphView> & {
  onReloadResult?: () => Promise<unknown> | unknown;
};

type StatusFilter = "pending" | "all" | ImageClusterGroupStatus;

const STATUS_FILTERS: Array<{ value: StatusFilter; label: string }> = [
  { value: "pending", label: "待处理" },
  { value: "all", label: "全部" },
  { value: "active", label: "活跃" },
  { value: "saved", label: "已收藏" },
  { value: "fixed", label: "已固定" },
  { value: "ignored", label: "已忽略" },
  { value: "reviewed", label: "已复核" },
];

const TAG_MODE_LABELS: Record<BulkTagMode, string> = {
  append: "追加",
  replace: "替换",
  remove: "移除",
};

function ClusterPickThumbnail({ group }: { group: ImageClusterGroup }) {
  const node =
    group.preview_nodes.find((item) => item.asset.asset_id === group.representative_asset_id) || group.preview_nodes[0];
  return (
    <i className="cluster-pick-thumb" aria-hidden="true">
      {node && <ThumbnailPreview asset={node.asset} />}
    </i>
  );
}

export function ClusterWorkbench({ result, job, onReloadResult, ...graphProps }: ClusterWorkbenchProps) {
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("pending");
  const [saveGroupId, setSaveGroupId] = useState<string | null>(null);
  const [tagGroupId, setTagGroupId] = useState<string | null>(null);
  const [explanationGroupId, setExplanationGroupId] = useState<string | null>(null);
  const runId = result?.run_id || result?.job.run_id || job?.run_id || null;
  const selection = useImageClusterSelection(runId);
  const actions = useImageClusterActions({ runId, onCompleted: onReloadResult });
  const explanations = useImageClusterExplanation(runId);

  const visibleGroups = useMemo(() => filterGroups(result?.clusters || [], statusFilter), [result?.clusters, statusFilter]);
  const filteredResult = useMemo(() => filterClusterResultForWorkbench(result, visibleGroups, statusFilter), [result, statusFilter, visibleGroups]);
  const selectedGroup = result?.clusters.find((group) => group.cluster_id === graphProps.selectedClusterId) || null;
  const selectedIds = selection.selectedGroupIds.filter((groupId) => visibleGroups.some((group) => group.cluster_id === groupId));
  const canAct = Boolean(runId) && selectedIds.length > 0 && !actions.busyAction;
  const mapNodeCount = filteredResult?.map_nodes?.length || 0;
  const hasMapLayout = Boolean(filteredResult?.map_nodes?.length);

  useEffect(() => {
    if (!graphProps.selectedClusterId) return;
    if (visibleGroups.some((group) => group.cluster_id === graphProps.selectedClusterId)) return;
    graphProps.onSelectCluster(null);
  }, [graphProps.onSelectCluster, graphProps.selectedClusterId, visibleGroups]);

  async function explain(groupId: string) {
    setExplanationGroupId(groupId);
    await explanations.loadExplanation(groupId);
  }

  if (!result) {
    return (
      <div className="cluster-workbench cluster-workbench-empty">
        <ClusterGraphView result={filteredResult} job={job} {...graphProps} />
      </div>
    );
  }

  return (
    <div className="cluster-workbench cluster-workbench-immersive">
      <main className="cluster-workbench-map-stage" aria-label="三维聚类工作台">
        {filteredResult && hasMapLayout ? (
          <ClusterScene3D
            result={filteredResult}
            selectedClusterId={graphProps.selectedClusterId}
            onSelectCluster={graphProps.onSelectCluster}
            onOpenAsset={graphProps.onOpenAsset}
          />
        ) : (
          <ClusterGraphView result={filteredResult} job={job} initialDisplayMode="groups" {...graphProps} />
        )}

        <div className="cluster-left-rail">
          <section className="cluster-map-hud cluster-map-overview" aria-label="聚类整理概览">
            <div>
              <span>
                <MapIcon size={15} />
                聚类整理
              </span>
              <strong>{formatCount(mapNodeCount)}</strong>
              <em>当前空间节点</em>
            </div>
            <div className="cluster-map-hud-metrics">
              <span>{formatCount(result.cluster_count)} 个相似簇</span>
              <span>{formatCount(result.total_images)} 张图片</span>
              <span>{formatCount(result.missing_vectors)} 缺向量</span>
            </div>
            <div className="cluster-map-hud-actions">
              <button onClick={graphProps.onRefresh} disabled={graphProps.busy}>
                <RotateCcw size={14} />
                重新分析
              </button>
              <button onClick={graphProps.onBackToGrid}>返回浏览</button>
            </div>
          </section>

          <aside className="cluster-map-queue" aria-label="聚类整理队列">
            <header>
              <strong>整理队列</strong>
              <span>{formatCount(visibleGroups.length)} 个簇</span>
            </header>
            <section className="cluster-status-filter-panel" aria-label="簇状态筛选">
              <h3>
                <Filter size={14} />
                状态
              </h3>
              <div className="cluster-status-filters">
                {STATUS_FILTERS.map((filter) => (
                  <button
                    key={filter.value}
                    className={statusFilter === filter.value ? "active" : ""}
                    onClick={() => setStatusFilter(filter.value)}
                    aria-pressed={statusFilter === filter.value}
                  >
                    <span>{filter.label}</span>
                    <strong>{countGroups(result.clusters, filter.value)}</strong>
                  </button>
                ))}
              </div>
            </section>
            <section className="cluster-queue-selection" aria-label="批量选择簇">
              <button onClick={() => selection.selectVisible(visibleGroups.map((group) => group.cluster_id))} disabled={!visibleGroups.length}>
                <CheckSquare size={14} />
                选择可见
              </button>
              <button onClick={selection.clearSelection} disabled={!selectedIds.length}>
                <Square size={14} />
                清空
              </button>
            </section>
            <section className="cluster-pick-list" aria-label="可见簇">
              {visibleGroups.slice(0, 60).map((group) => (
                <div key={group.cluster_id} className={graphProps.selectedClusterId === group.cluster_id ? "cluster-pick-row selected" : "cluster-pick-row"}>
                  <input
                    type="checkbox"
                    aria-label={`选择 ${group.label}`}
                    checked={selection.selectedGroupIdSet.has(group.cluster_id)}
                    onChange={() => selection.toggleGroup(group.cluster_id)}
                  />
                  <button type="button" onClick={() => graphProps.onSelectCluster(group.cluster_id)}>
                    <ClusterPickThumbnail group={group} />
                    <span>{group.label}</span>
                    <em>
                      {formatCount(group.size)} 张 · {statusLabel(group)}
                    </em>
                  </button>
                </div>
              ))}
              {!visibleGroups.length && <p>这个状态下没有可见簇。</p>}
            </section>
          </aside>
        </div>

        {selectedIds.length > 0 && (
          <section className="cluster-bulk-action-bar" aria-label="批量整理操作">
            <span>已选择 {formatCount(selectedIds.length)} 个簇</span>
            <button disabled={!canAct} onClick={() => void actions.bulkDecision(selectedIds, "review")}>
              <Check size={14} />
              复核
            </button>
            <button disabled={!canAct} onClick={() => void actions.bulkDecision(selectedIds, "fix")}>
              <Lock size={14} />
              固定
            </button>
            <button disabled={!canAct} onClick={() => void actions.bulkDecision(selectedIds, "ignore")}>
              <EyeOff size={14} />
              忽略
            </button>
          </section>
        )}
      </main>

      <aside className={selectedGroup ? "cluster-detail-drawer open" : "cluster-detail-drawer"} aria-label="当前簇整理">
        {selectedGroup ? (
          <>
            <header>
              <div>
                <span>当前簇</span>
                <strong>{selectedGroup.label}</strong>
              </div>
              <button onClick={() => graphProps.onSelectCluster(null)} aria-label="关闭簇详情">
                <X size={15} />
              </button>
            </header>
            <section className="cluster-detail-hero">
              <span>
                {formatCount(selectedGroup.size)} 张
                {selectedGroup.average_similarity !== null && selectedGroup.average_similarity !== undefined
                  ? ` · 平均相似 ${formatPercent(selectedGroup.average_similarity)}`
                  : ""}
              </span>
              <div className="cluster-detail-badges">
                {detailBadges(selectedGroup).map((badge) => (
                  <em key={badge}>{badge}</em>
                ))}
              </div>
            </section>
            <section className="cluster-detail-preview" aria-label="当前簇预览">
              {selectedGroup.preview_nodes.slice(0, 8).map((node) => (
                <button key={node.asset.asset_id} title={node.asset.relative_path} onClick={() => graphProps.onOpenAsset(node.asset)}>
                  <ThumbnailPreview asset={node.asset} />
                  <span>{assetTitle(node.asset)}</span>
                </button>
              ))}
            </section>
            <section className="cluster-current-actions" aria-label="当前簇整理操作">
              <button onClick={() => setSaveGroupId(selectedGroup.cluster_id)} disabled={!runId || Boolean(actions.busyAction)}>
                <BookmarkPlus size={15} />
                保存收藏集
              </button>
              <button onClick={() => setTagGroupId(selectedGroup.cluster_id)} disabled={!runId || Boolean(actions.busyAction)}>
                <Tags size={15} />
                打标签
              </button>
              <button onClick={() => void explain(selectedGroup.cluster_id)} disabled={!runId || explanations.loadingGroupId === selectedGroup.cluster_id}>
                <Info size={15} />
                为什么相似
              </button>
              <button
                onClick={() =>
                  void (selectedGroup.status === "ignored"
                    ? actions.unignoreGroup(selectedGroup.cluster_id)
                    : actions.ignoreGroup(selectedGroup.cluster_id))
                }
                disabled={!runId || Boolean(actions.busyAction)}
              >
                <EyeOff size={15} />
                {selectedGroup.status === "ignored" ? "取消忽略" : "忽略"}
              </button>
              <button
                onClick={() =>
                  void (selectedGroup.status === "fixed" ? actions.unfixGroup(selectedGroup.cluster_id) : actions.fixGroup(selectedGroup.cluster_id))
                }
                disabled={!runId || Boolean(actions.busyAction)}
              >
                <Lock size={15} />
                {selectedGroup.status === "fixed" ? "取消固定" : "固定"}
              </button>
              <button
                onClick={() =>
                  void (selectedGroup.reviewed ? actions.unreviewGroup(selectedGroup.cluster_id) : actions.reviewGroup(selectedGroup.cluster_id))
                }
                disabled={!runId || Boolean(actions.busyAction)}
              >
                <Check size={15} />
                {selectedGroup.reviewed ? "取消复核" : "复核"}
              </button>
            </section>
            {(actions.actionError || explanations.error) && (
              <div className="cluster-action-message error" role="alert">
                {actions.actionError || explanations.error}
              </div>
            )}
            {actions.lastAction && (
              <div className={actions.lastAction.status === "completed" ? "cluster-action-message" : "cluster-action-message warning"} role="status">
                <span>
                  {actions.lastAction.action}: {actions.lastAction.status}
                </span>
                {actions.lastAction.failed?.length > 0 && <span>{actions.lastAction.failed.length} 项失败</span>}
                <button onClick={actions.clearLastAction} aria-label="关闭操作结果">
                  <X size={14} />
                </button>
              </div>
            )}
          </>
        ) : (
          <section className="cluster-detail-empty">
            <MapIcon size={28} />
            <strong>选择一个相似簇</strong>
            <span>点击地图代表图或整理队列中的簇，查看成员、解释和整理动作。</span>
          </section>
        )}
      </aside>

      {saveGroupId && (
        <SaveClusterCollectionDialog
          group={result.clusters.find((group) => group.cluster_id === saveGroupId) || null}
          busy={Boolean(actions.busyAction)}
          onClose={() => setSaveGroupId(null)}
          onSave={async (name) => {
            await actions.saveGroupCollection(saveGroupId, { mode: "create", collection_name: name });
            setSaveGroupId(null);
          }}
        />
      )}
      {tagGroupId && (
        <ClusterTagDialog
          group={result.clusters.find((group) => group.cluster_id === tagGroupId) || null}
          busy={Boolean(actions.busyAction)}
          onClose={() => setTagGroupId(null)}
          onSave={async (mode, tags) => {
            await actions.tagGroup(tagGroupId, { mode, tags });
            setTagGroupId(null);
          }}
        />
      )}
      {explanationGroupId && (
        <ClusterExplanationDrawer
          group={result.clusters.find((group) => group.cluster_id === explanationGroupId) || null}
          explanation={explanations.explanations[explanationGroupId]}
          loading={explanations.loadingGroupId === explanationGroupId}
          onClose={() => setExplanationGroupId(null)}
        />
      )}
    </div>
  );
}

function filterClusterResultForWorkbench(
  result: ImageClusterResult | null,
  visibleGroups: ImageClusterGroup[],
  statusFilter: StatusFilter,
): ImageClusterResult | null {
  if (!result) return result;
  const visibleGroupIds = new Set(visibleGroups.map((group) => group.cluster_id));
  const showSingletonsOnMap = statusFilter === "all" || statusFilter === "pending" || statusFilter === "active";
  const mapNodes = (result.map_nodes || []).filter((node) => {
    if (!node.cluster_id) return showSingletonsOnMap;
    return visibleGroupIds.has(node.cluster_id);
  });
  const visibleAssetIds = new Set(mapNodes.map((node) => node.asset_id));
  return {
    ...result,
    clusters: visibleGroups,
    cluster_count: visibleGroups.length,
    map_nodes: mapNodes,
    map_edges: (result.map_edges || []).filter((edge) => visibleAssetIds.has(edge.source_asset_id) && visibleAssetIds.has(edge.target_asset_id)),
  };
}

function filterGroups(groups: ImageClusterGroup[], statusFilter: StatusFilter) {
  if (statusFilter === "all") return groups;
  if (statusFilter === "pending") {
    return groups.filter((group) => (group.status || "active") === "active" && !group.reviewed);
  }
  if (statusFilter === "reviewed") {
    return groups.filter((group) => Boolean(group.reviewed));
  }
  return groups.filter((group) => (group.status || "active") === statusFilter);
}

function countGroups(groups: ImageClusterGroup[], statusFilter: StatusFilter) {
  return filterGroups(groups, statusFilter).length;
}

function statusLabel(group: ImageClusterGroup) {
  if (group.reviewed) return `${statusName(group.status)} / 已复核`;
  return statusName(group.status);
}

function statusName(status: ImageClusterGroupStatus | null | undefined) {
  if (status === "ignored") return "已忽略";
  if (status === "fixed") return "已固定";
  if (status === "saved") return "已收藏";
  if (status === "reviewed") return "已复核";
  if (status === "superseded") return "已替换";
  return "活跃";
}

function detailBadges(group: ImageClusterGroup) {
  const badges = [statusName(group.status)];
  if (group.reviewed && group.status !== "reviewed") badges.push("已复核");
  return badges;
}

function SaveClusterCollectionDialog({
  group,
  busy,
  onClose,
  onSave,
}: {
  group: ImageClusterGroup | null;
  busy: boolean;
  onClose: () => void;
  onSave: (name: string) => Promise<void>;
}) {
  const [name, setName] = useState(group ? `${group.label} 收藏集` : "相似照片收藏集");
  return (
    <div className="cluster-dialog-backdrop" role="presentation">
      <section className="cluster-dialog" role="dialog" aria-modal="true" aria-label="保存簇为收藏集">
        <header>
          <strong>保存为收藏集</strong>
          <button onClick={onClose} aria-label="关闭">
            <X size={16} />
          </button>
        </header>
        <label>
          收藏集名称
          <input value={name} onChange={(event) => setName(event.target.value)} autoFocus />
        </label>
        <footer>
          <button onClick={onClose}>取消</button>
          <button onClick={() => void onSave(name)} disabled={busy || !name.trim()}>
            保存
          </button>
        </footer>
      </section>
    </div>
  );
}

function ClusterTagDialog({
  group,
  busy,
  onClose,
  onSave,
}: {
  group: ImageClusterGroup | null;
  busy: boolean;
  onClose: () => void;
  onSave: (mode: BulkTagMode, tags: string[]) => Promise<void>;
}) {
  const [mode, setMode] = useState<BulkTagMode>("append");
  const [tagText, setTagText] = useState("");
  const tags = tagText
    .split(",")
    .map((tag) => tag.trim())
    .filter(Boolean);
  return (
    <div className="cluster-dialog-backdrop" role="presentation">
      <section className="cluster-dialog" role="dialog" aria-modal="true" aria-label="批量标签">
        <header>
          <strong>{group ? `${group.label} 标签` : "标签"}</strong>
          <button onClick={onClose} aria-label="关闭">
            <X size={16} />
          </button>
        </header>
        <div className="segmented-control">
          {(["append", "replace", "remove"] as BulkTagMode[]).map((item) => (
            <button key={item} className={mode === item ? "active" : ""} onClick={() => setMode(item)} type="button">
              {TAG_MODE_LABELS[item]}
            </button>
          ))}
        </div>
        <label>
          标签，逗号分隔
          <input value={tagText} onChange={(event) => setTagText(event.target.value)} autoFocus />
        </label>
        <footer>
          <button onClick={onClose}>取消</button>
          <button onClick={() => void onSave(mode, tags)} disabled={busy || tags.length === 0}>
            应用
          </button>
        </footer>
      </section>
    </div>
  );
}

function ClusterExplanationDrawer({
  group,
  explanation,
  loading,
  onClose,
}: {
  group: ImageClusterGroup | null;
  explanation?: ImageClusterExplanation;
  loading: boolean;
  onClose: () => void;
}) {
  return (
    <aside className="cluster-explanation-drawer" aria-label="为什么相似">
      <header>
        <strong>{group ? `${group.label} 的相似原因` : "相似原因"}</strong>
        <button onClick={onClose} aria-label="关闭">
          <X size={16} />
        </button>
      </header>
      {loading && <p>正在加载解释...</p>}
      {!loading && explanation && (
        <>
          <p>{explanation.summary}</p>
          <div className="cluster-explanation-edge-list">
            {explanation.edges.slice(0, 8).map((edge) => (
              <section key={`${edge.source_asset_id}-${edge.target_asset_id}`}>
                <strong>{Math.round(edge.similarity * 100)}%</strong>
                <span>
                  {edge.source_asset_id} {"->"} {edge.target_asset_id}
                </span>
                <ul>
                  {edge.explanation.features.slice(0, 4).map((feature) => (
                    <li key={feature.feature_id}>
                      <span>{feature.label}</span>
                      <meter min={0} max={1} value={Math.max(0, Math.min(1, feature.contribution))} />
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        </>
      )}
      {!loading && !explanation && <p>暂无可展示的解释。</p>}
    </aside>
  );
}
