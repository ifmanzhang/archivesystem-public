import { FileText, Image as ImageIcon, Sparkles } from "lucide-react";
import { useMemo } from "react";
import type { CanonicalJob } from "../features/jobs";
import type { Asset, EmbeddingCoverage, MetadataCoverage, ThumbnailCoverage } from "../types";

type StatusStripProps = {
  thumbnailCoverage: ThumbnailCoverage | null;
  coverage: EmbeddingCoverage | null;
  metadataCoverage: MetadataCoverage | null;
  activeJobs: CanonicalJob[];
  visibleAssets: Asset[];
  totalAssets: number;
  viewMode: "browse" | "search";
};

export function StatusStrip({
  thumbnailCoverage,
  coverage,
  metadataCoverage,
  activeJobs,
  visibleAssets,
  totalAssets,
  viewMode,
}: StatusStripProps) {
  const visibleSummary = useMemo(() => summarizeVisibleAssets(visibleAssets), [visibleAssets]);
  const visibleSetIsCurrent = visibleSummary.total > 0 && (viewMode === "search" || visibleAssets.length === totalAssets);
  const thumbnailJob = activeJobs.find((job) => job.job_kind === "thumbnail");
  const embeddingJob = activeJobs.find((job) => job.job_kind === "embedding" || job.phase === "video_embedding");
  const metadataJob = activeJobs.find((job) => job.job_kind === "metadata");
  const thumbnailText =
    visibleSetIsCurrent
      ? `${visibleSummary.thumbnails}/${visibleSummary.total}`
      : thumbnailJob && thumbnailJob.total_items > 0
        ? `${thumbnailJob.processed_items}/${thumbnailJob.total_items}`
        : thumbnailCoverage
          ? `${thumbnailCoverage.generated_images}/${thumbnailCoverage.total_images}`
          : "";
  const embeddingText =
    visibleSetIsCurrent
      ? `${visibleSummary.embeddings}/${visibleSummary.total}`
      : embeddingJob && embeddingJob.total_items > 0
        ? `${embeddingJob.processed_items}/${embeddingJob.total_items}`
        : coverage
          ? `${coverage.indexed_images}/${coverage.total_images}`
          : "";
  const metadataText = metadataCoverage
    ? `${metadataReadCount(metadataCoverage, metadataJob)}/${metadataCoverage.total_images}`
    : metadataJob && metadataJob.total_items > 0
      ? `${metadataJob.success_items}/${metadataJob.total_items}`
      : "";
  return (
    <div className="status-strip">
      {thumbnailText && (
        <span title="缩略图已生成数量 / 全部图片数量">
          <ImageIcon size={14} />
          {thumbnailText}
        </span>
      )}
      {embeddingText && (
        <span title={coverage?.qdrant_collection || "图片向量已生成数量 / 全部图片数量"}>
          <Sparkles size={14} />
          {embeddingText}
        </span>
      )}
      {metadataText && (
        <span title="EXIF 已读取数量 / 全部图片数量">
          <FileText size={14} />
          {metadataText}
        </span>
      )}
    </div>
  );
}

function metadataReadCount(coverage: MetadataCoverage, job?: CanonicalJob) {
  if (!job || job.total_items <= 0) return coverage.read_images;
  return Math.min(coverage.total_images, coverage.read_images + job.success_items);
}

function summarizeVisibleAssets(assets: Asset[]) {
  const statusAssets = assets.filter((asset) => asset.media_type === "image" || asset.media_type === "video");
  return {
    total: statusAssets.length,
    thumbnails: statusAssets.filter((asset) => asset.thumbnail_status === "ready").length,
    embeddings: statusAssets.filter((asset) => asset.embedding_status === "indexed").length,
  };
}
