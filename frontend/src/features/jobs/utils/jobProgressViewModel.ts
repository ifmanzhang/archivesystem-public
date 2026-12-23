import type { CanonicalJob } from "../models";
import { safeJsonObject } from "./jobModel";

export type JobProgressViewModel = {
  key: string;
  jobs: CanonicalJob[];
  representativeJob: CanonicalJob;
  progress: Record<string, unknown>;
  title: string;
  totalItems: number;
  processedItems: number;
  failedItems: number;
  percent: number;
  indeterminate: boolean;
  phaseLabel: string;
  fpsAverage: number;
  framesDone: number;
  etaSeconds: number | null;
};

export function buildJobProgressViewModels(jobs: CanonicalJob[], nowMs = Date.now()): JobProgressViewModel[] {
  return groupProgressJobs(jobs).map(([key, groupedJobs]) => {
    const representativeJob = pickRepresentativeJob(groupedJobs);
    const progress = safeJsonObject(representativeJob.progress_json);
    const totalItems = groupedJobs.reduce((sum, job) => sum + Math.max(0, job.total_items), 0);
    const processedItems = groupedJobs.reduce((sum, job) => sum + Math.max(0, job.processed_items), 0);
    const failedItems = groupedJobs.reduce((sum, job) => sum + Math.max(0, job.failed_items), 0);
    const indeterminate = representativeJob.job_kind === "scan" && representativeJob.status === "running" && representativeJob.phase === "discovering";
    const percent = indeterminate ? 100 : totalItems > 0 ? Math.min(100, Math.round((processedItems / totalItems) * 100)) : 0;
    return {
      key,
      jobs: groupedJobs,
      representativeJob,
      progress,
      title: `${jobKindLabel(representativeJob.job_kind)}${groupedJobs.length > 1 ? ` × ${groupedJobs.length}` : ""}`,
      totalItems,
      processedItems,
      failedItems,
      percent,
      indeterminate,
      phaseLabel: jobPhaseLabel(representativeJob, progress),
      fpsAverage: Number(progress.fps_average || 0),
      framesDone: Number(progress.frames_done || 0),
      etaSeconds: estimateRemainingSeconds(representativeJob, progress, processedItems, totalItems, indeterminate, nowMs),
    };
  });
}

export function jobKindLabel(jobKind: string) {
  const labels: Record<string, string> = {
    scan: "导入扫描",
    metadata: "补充元数据",
    thumbnail: "生成预览图",
    embedding: "生成向量",
    video: "视频代理/镜头索引",
    image_cluster: "聚类图谱",
    copy_verify: "拷贝校验",
    import_preflight: "导入执行",
    storage_cleanup: "存储清理",
    archive_package: "归档包",
    diagnostics_action: "诊断操作",
  };
  return labels[jobKind] || jobKind || "后台任务";
}

export function formatJobDuration(seconds: number) {
  if (!Number.isFinite(seconds)) return "--";
  const total = Math.max(0, Math.round(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const remainingSeconds = total % 60;
  if (hours > 0) return `${hours}时${String(minutes).padStart(2, "0")}分`;
  if (minutes > 0) return `${minutes}分${String(remainingSeconds).padStart(2, "0")}秒`;
  return `${remainingSeconds}秒`;
}

function groupProgressJobs(jobs: CanonicalJob[]) {
  const groups = new Map<string, CanonicalJob[]>();
  for (const job of jobs) {
    const key =
      job.job_kind === "thumbnail"
        ? `${job.root_id || ""}:thumbnail`
        : ["embedding", "video"].includes(job.job_kind)
          ? `${job.root_id || ""}:${job.job_kind}:${job.status}:${job.phase}`
          : job.job_id;
    groups.set(key, [...(groups.get(key) || []), job]);
  }
  return Array.from(groups.entries());
}

function pickRepresentativeJob(jobs: CanonicalJob[]) {
  return jobs.find((job) => job.status === "running" && job.total_items > 0) || jobs.find((job) => job.status !== "queued" && job.phase !== "queued") || jobs[0];
}

function jobPhaseLabel(job: CanonicalJob, progress: Record<string, unknown>) {
  const progressLabel = progress.phase_label;
  if (typeof progressLabel === "string" && progressLabel.trim()) return progressLabel;
  const labels: Record<string, string> = {
    planning: "正在规划",
    queued: "等待开始",
    discovering: "正在发现文件",
    metadata_extracting: "正在读取元数据",
    thumbnailing: "正在生成缩略图",
    embedding_loading: "正在加载模型",
    embedding_preprocessing: "正在准备向量输入",
    embedding_inference: "正在计算向量",
    qdrant_upsert: "正在写入向量库",
    scope_loading: "正在收集当前范围",
    vector_loading: "正在读取图像向量",
    clustering_similarity: "正在计算加权相似度",
    clustering_exact: "正在计算相似簇",
    clustering_approx: "正在计算相似簇",
    map_layout: "正在生成三维聚类空间",
    result_ready: "聚类图谱已生成",
    video_proxy: "正在生成视频代理",
    proxy_rendering: "正在生成视频代理",
    video_shot_detect: "正在切分兴趣点",
    video_keyframe_extract: "正在提取关键帧",
    video_embedding: "正在生成视频向量",
    video_proxy_cleanup: "正在清理代理",
    paused: "已暂停",
    cancelling: "正在取消",
    failed: "失败",
  };
  return labels[job.phase] || job.phase || job.status;
}

function estimateRemainingSeconds(
  job: CanonicalJob,
  progress: Record<string, unknown>,
  processed: number,
  total: number,
  indeterminate: boolean,
  nowMs: number,
): number | null {
  const framesDone = Number(progress.frames_done || 0);
  const totalFrames = Number(progress.total_frames || 0);
  const fpsAverage = Number(progress.fps_average || 0);
  if (totalFrames > 0 && framesDone > 0 && framesDone < totalFrames && fpsAverage > 0) {
    return Math.max(0, Math.round((totalFrames - framesDone) / fpsAverage));
  }
  const backendEta = Number(progress.eta_seconds ?? progress.eta);
  if (Number.isFinite(backendEta) && backendEta >= 0) return Math.round(backendEta);
  if (indeterminate || total <= 0 || processed <= 0) return null;
  if (processed >= total) return 0;
  const startedAt = parseDateMs(job.started_at || job.created_at);
  if (!startedAt || nowMs <= startedAt) return null;
  const elapsedSeconds = (nowMs - startedAt) / 1000;
  if (elapsedSeconds < 1) return null;
  const unitsPerSecond = processed / elapsedSeconds;
  if (!Number.isFinite(unitsPerSecond) || unitsPerSecond <= 0) return null;
  return Math.max(0, Math.round((total - processed) / unitsPerSecond));
}

function parseDateMs(value?: string | null) {
  if (!value) return 0;
  const normalized = value.includes("T") ? value : value.replace(" ", "T");
  const ms = new Date(normalized).getTime();
  return Number.isNaN(ms) ? 0 : ms;
}
