import type { ImageClusterGroup, ImageClusterJob } from "../models";

export function imageClusterPhaseLabel(job: ImageClusterJob | null | undefined) {
  const progressLabel = job?.progress?.phase_label;
  if (typeof progressLabel === "string" && progressLabel.trim()) {
    return progressLabel;
  }
  switch (job?.scan_phase) {
    case "scope_loading":
      return "正在收集当前范围";
    case "vector_loading":
      return "正在读取图像向量";
    case "clustering_similarity":
      return "正在计算加权相似度";
    case "clustering_exact":
    case "clustering_approx":
      return "正在计算相似簇";
    case "map_layout":
      return "正在生成三维聚类空间";
    case "result_ready":
      return "正在生成图谱";
    case "failed":
      return "聚类失败";
    default:
      return "正在准备聚类分析";
  }
}

export function activeImageClusterPhaseLabel(job: ImageClusterJob | null | undefined) {
  return isActiveImageClusterJob(job?.status) ? imageClusterPhaseLabel(job) : "";
}

export function imageClusterProgressText(job: ImageClusterJob | null | undefined, fallback = "后台任务运行中") {
  const progress = job?.progress || {};
  const processed = numericProgress(progress, "processed");
  const total = numericProgress(progress, "total") || job?.total_images || null;
  if (processed !== null && total) {
    return `${processed.toLocaleString()} / ${total.toLocaleString()} ${imageClusterProgressUnit(job, progress)}`;
  }
  if (job?.algorithm_mode === "exact") return "精确层次聚类";
  if (job?.algorithm_mode === "approx") return "近似近邻图聚类";
  return fallback;
}

export function activeImageClusterProgressText(job: ImageClusterJob | null | undefined) {
  return isActiveImageClusterJob(job?.status) ? imageClusterProgressText(job, "") : "";
}

export function imageClusterAlgorithmLabel(mode: string | null | undefined) {
  if (mode === "exact") return "精确层次聚类";
  if (mode === "approx") return "近似近邻图聚类";
  return "自动选择";
}

export function imageClusterTightnessLabel(value: string | null | undefined) {
  if (value === "strict") return "严格";
  if (value === "loose") return "宽松";
  return "标准";
}

export function imageClusterPreviewFormats(group: ImageClusterGroup) {
  const formats = Array.from(
    new Set(
      group.preview_nodes
        .map((node) => String(node.asset.file_format || "").trim().toUpperCase())
        .filter(Boolean),
    ),
  );
  if (!formats.length) return "";
  const visible = formats.slice(0, 3).join(" / ");
  return formats.length > 3 ? `${visible} +${formats.length - 3}` : visible;
}

export function imageClusterPreviewFormatDistribution(group: ImageClusterGroup) {
  const counts = new Map<string, number>();
  for (const node of group.preview_nodes) {
    const format = String(node.asset.file_format || "").trim().toUpperCase();
    if (!format) continue;
    counts.set(format, (counts.get(format) || 0) + 1);
  }
  const entries = Array.from(counts.entries());
  if (!entries.length) return "";
  const visible = entries.slice(0, 3).map(([format, count]) => `${format} ${count}`).join(" / ");
  return entries.length > 3 ? `${visible} +${entries.length - 3}` : visible;
}

export function imageClusterPreviewShotRange(group: ImageClusterGroup) {
  const days = Array.from(
    new Set(
      group.preview_nodes
        .map((node) => String(node.asset.shot_at || "").slice(0, 10))
        .filter((value) => /^\d{4}-\d{2}-\d{2}$/.test(value)),
    ),
  ).sort();
  if (!days.length) return "";
  return days[0] === days[days.length - 1] ? days[0] : `${days[0]} 至 ${days[days.length - 1]}`;
}

export function isActiveImageClusterJob(status: string | undefined) {
  return status === "created" || status === "running" || status === "pausing" || status === "paused" || status === "cancelling";
}

function numericProgress(progress: Record<string, unknown>, key: string) {
  const value = progress[key];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function imageClusterProgressUnit(job: ImageClusterJob | null | undefined, progress: Record<string, unknown>) {
  const explicitUnit = progress.unit_label;
  if (typeof explicitUnit === "string" && explicitUnit.trim()) {
    return explicitUnit.trim();
  }
  const phase = String(progress.phase || job?.scan_phase || "");
  if (phase === "clustering_similarity") {
    return "项特征";
  }
  return "张";
}
