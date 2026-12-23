import { formatBytes } from "../../../../utils/formatting";
import type { CleanupPlan, DiagnosticActionPlan } from "../../models";

export type ReviewPlan = CleanupPlan | DiagnosticActionPlan;
export type ReviewGroup = NonNullable<CleanupPlan["matched_groups"]>[number];
export type ReviewType = NonNullable<CleanupPlan["matched_types"]>[number];
export type PlanImpactCopy = {
  title: string;
  subtitle: string;
  countLabel: string;
  firstColumn: string;
  secondColumn: string;
  empty: string;
  assetSampleTitle: string;
  artifactSampleTitle: string;
  compactTypeTotals?: boolean;
};
export type PlanPathImpact = {
  key: string;
  label: string;
  detail: string;
  status: string;
  items: number;
  bytes: number;
  typeTotals: ReviewType[];
  sampleAssetPaths: string[];
  sampleArtifactPaths: string[];
};

export function typeLabel(item: ReviewType) {
  if (item.type === "sqlite_wal") return "SQLite 日志与空闲页";
  if (item.type === "job_history") return "历史任务明细";
  return item.label || item.type;
}

export function planActionId(plan: ReviewPlan) {
  return "action_id" in plan ? plan.action_id : "cleanup_derived_data";
}

export function impactCopyForPlan(plan: ReviewPlan): PlanImpactCopy {
  const actionId = planActionId(plan);
  if (actionId === "delete_orphan_qdrant_collections") {
    return {
      title: "即将删除的孤儿 Qdrant 集合",
      subtitle: "只删除 SQLite 当前没有引用的索引集合；不会删除素材、SQLite 记录或派生文件。",
      countLabel: "个集合",
      firstColumn: "索引集合",
      secondColumn: "对应索引对象",
      empty: "当前计划没有孤儿 Qdrant 集合。",
      assetSampleTitle: "关联素材",
      artifactSampleTitle: "索引集合",
    };
  }
  if (actionId === "reset_model_cache") {
    return {
      title: "即将重置的模型缓存目录",
      subtitle: "只删除允许范围内的模型缓存目录；后续需要时会重新下载或生成。",
      countLabel: "个目录",
      firstColumn: "模型缓存目录",
      secondColumn: "缓存文件数量",
      empty: "当前计划没有可重置的模型缓存目录。",
      assetSampleTitle: "关联素材",
      artifactSampleTitle: "缓存目录",
      compactTypeTotals: true,
    };
  }
  if ("action_id" in plan && actionId === "cleanup_derived_data") {
    return {
      title: "即将清理的未使用缓存文件",
      subtitle: "只包含 SQLite 当前没有引用的缓存文件和临时运行残留；正常使用中的缩略图、预览、视频代理和关键帧会保留。",
      countLabel: "个缓存目录",
      firstColumn: "缓存目录 / 文件范围",
      secondColumn: "未引用文件数量",
      empty: "当前没有扫描到未使用的派生缓存残留。",
      assetSampleTitle: "关联素材",
      artifactSampleTitle: "未引用缓存文件",
    };
  }
  return {
    title: "即将清理的素材原始路径",
    subtitle: "按素材原始路径汇总缩略图、预览、代理、关键帧、向量和历史任务数量。",
    countLabel: "个范围",
    firstColumn: "原始素材路径 / 范围",
    secondColumn: "对应派生数据数量",
    empty: "当前计划没有返回可按素材路径展示的清理对象。",
    assetSampleTitle: "素材路径",
    artifactSampleTitle: "缓存/索引对象",
  };
}

export function maintenanceDescription(item: ReviewType) {
  switch (item.type) {
    case "job_history":
      return "压缩旧任务明细记录，保留任务摘要。";
    case "temp_video_proxies":
      return "清理 archive_data/temp/video_proxies 下的临时运行残留。";
    case "legacy_video_proxies":
      return "删除 SQLite 没有引用的孤儿视频代理文件，保留正常代理缓存。";
    case "sqlite_wal":
      return "整理 SQLite 写入日志和可回收空间。";
    default:
      return "整理该维护项。";
  }
}

export function scopeLabel(group: ReviewGroup) {
  if (group.asset_path && group.root_name) return `${group.root_name} / ${group.asset_path}`;
  if (group.asset_path) return group.asset_path;
  if (group.collection) return `Qdrant 集合：${group.collection}`;
  if (typeof group.exists === "boolean") return group.type_label || "模型缓存目录";
  if (group.root_name && group.folder_path) return `${group.root_name} / ${group.folder_path}`;
  if (group.root_name) return group.root_name;
  if (group.root_path) return group.root_path;
  if (group.folder_path) return group.folder_path;
  return "全局缓存/数据库";
}

export function scopeDetail(group: ReviewGroup) {
  if (group.root_path && group.asset_path) return `${group.root_path} / ${group.asset_path}`;
  if (group.collection) return "SQLite 当前没有引用";
  if (group.root_path && group.folder_path) return `${group.root_path} / ${group.folder_path}`;
  if (group.root_path) return group.root_path;
  if (typeof group.exists === "boolean" && group.folder_path) return group.folder_path;
  return "";
}

export function scopeStatus(group: ReviewGroup) {
  const parts: string[] = [];
  if (group.root_status) parts.push(`素材目录 ${group.root_status}`);
  if (typeof group.folder_exists === "boolean") parts.push(group.folder_exists ? "源文件夹存在" : "源文件夹不可访问");
  if (typeof group.exists === "boolean") parts.push(group.exists ? "缓存目录存在" : "缓存目录不存在");
  if (group.collection) parts.push("孤儿索引");
  return parts.join(" · ") || "已统计";
}

export function buildPathImpacts(plan: ReviewPlan): PlanPathImpact[] {
  const impacts = new Map<string, PlanPathImpact>();
  (plan.matched_groups || []).forEach((group, index) => {
    const key = impactKey(group, index);
    const impact = impacts.get(key) || {
      key,
      label: impactLabel(group),
      detail: impactDetail(group),
      status: scopeStatus(group),
      items: 0,
      bytes: 0,
      typeTotals: [],
      sampleAssetPaths: [],
      sampleArtifactPaths: [],
    };
    impact.items += group.items || 0;
    impact.bytes += group.bytes || 0;
    impact.typeTotals = mergeTypeTotal(impact.typeTotals, {
      type: group.type,
      label: group.type_label || group.type,
      items: group.items || 0,
      bytes: group.bytes || 0,
    });
    appendUnique(impact.sampleAssetPaths, group.sample_asset_paths || [], 8);
    appendUnique(impact.sampleArtifactPaths, group.sample_artifact_paths || [], 8);
    impacts.set(key, impact);
  });
  return Array.from(impacts.values()).sort((left, right) => left.label.localeCompare(right.label));
}

function mergeTypeTotal(items: ReviewType[], next: ReviewType) {
  const existing = items.find((item) => item.type === next.type);
  if (existing) {
    existing.items += next.items;
    existing.bytes += next.bytes;
    return items;
  }
  return [...items, { ...next }];
}

function appendUnique(target: string[], values: string[], limit: number) {
  values.forEach((value) => {
    if (value && target.length < limit && !target.includes(value)) target.push(value);
  });
}

export function impactKey(group: ReviewGroup, index: number) {
  if (group.asset_path) return `asset:${group.root_id || ""}:${group.asset_path}`;
  if (group.collection) return `collection:${group.collection}`;
  if (group.root_id || group.folder_path) return `folder:${group.root_id || ""}:${group.folder_path || ""}`;
  if (typeof group.exists === "boolean" && group.folder_path) return `cache:${group.folder_path}`;
  return `global:${group.type}:${index}`;
}

function impactLabel(group: ReviewGroup) {
  if (group.asset_path && group.root_name) return `${group.root_name} / ${group.asset_path}`;
  if (group.asset_path) return group.asset_path;
  return scopeLabel(group);
}

function impactDetail(group: ReviewGroup) {
  if (group.root_path && group.asset_path) return `${group.root_path} / ${group.asset_path}`;
  return scopeDetail(group);
}

export function formatCount(value: number | null | undefined) {
  return (value || 0).toLocaleString();
}

export function formatParameters(value: number | null | undefined) {
  if (!value) return "未知";
  if (value >= 1_000_000_000) return `${(value / 1_000_000_000).toFixed(2)}B`;
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  return value.toLocaleString();
}

export function formatReviewBytes(value: number | null | undefined) {
  return typeof value === "number" ? formatBytes(value) : "无大小统计";
}
