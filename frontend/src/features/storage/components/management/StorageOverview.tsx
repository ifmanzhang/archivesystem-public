import { formatBytes } from "../../../../utils/formatting";
import type { DiagnosticCheck, StorageHealth, StorageSummary } from "../../models";
import { DiagnosticChecksPanel } from "./DiagnosticChecksPanel";

function StorageSummaryCard({ title, count, bytes }: { title: string; count: number; bytes?: number }) {
  return (
    <div className="storage-summary-card">
      <span>{title}</span>
      <strong>{count.toLocaleString()}</strong>
      {bytes !== undefined && <small>{formatBytes(bytes)}</small>}
    </div>
  );
}

export function StorageOverview({ summary, health, groupedChecks }: { summary: StorageSummary | null; health: StorageHealth | null; groupedChecks: Array<[string, DiagnosticCheck[]]> }) {
  return (
    <>
      <div className="storage-summary-grid">
        <StorageSummaryCard title="缩略图" count={summary?.artifacts.thumbnails.files || 0} bytes={summary?.artifacts.thumbnails.bytes || 0} />
        <StorageSummaryCard title="全分辨率预览" count={summary?.artifacts.full_previews.files || 0} bytes={summary?.artifacts.full_previews.bytes || 0} />
        <StorageSummaryCard title="调整预览" count={summary?.artifacts.adjusted_previews?.files || 0} bytes={summary?.artifacts.adjusted_previews?.bytes || 0} />
        <StorageSummaryCard title="视频代理" count={summary?.artifacts.video_proxies?.files || 0} bytes={summary?.artifacts.video_proxies?.bytes || 0} />
        <StorageSummaryCard title="视频关键帧" count={summary?.artifacts.video_keyframes?.files || 0} bytes={summary?.artifacts.video_keyframes?.bytes || 0} />
        <StorageSummaryCard title="向量" count={summary?.embeddings.points || 0} />
        <StorageSummaryCard title="历史任务" count={summary?.scan_jobs.historical || 0} />
      </div>

      {health && (
        <div className="storage-health-panel">
          <strong>健康检查</strong>
          <div className="storage-health-grid">
            <span>素材 {health.assets}</span>
            <span>图像 {health.images}</span>
            <span>缺缩略图 {health.missing_thumbnails}</span>
            <span>缺向量 {health.missing_embeddings}</span>
            <span>Qdrant 缺失 {health.missing_vectors}</span>
            <span>RAW 内嵌预览 {health.thumbnail_raw_embedded}</span>
            <span>RAW 完整解码 {health.thumbnail_raw_decoded}</span>
            <span>离线/缺失 {health.missing_files}</span>
          </div>
        </div>
      )}

      <DiagnosticChecksPanel groupedChecks={groupedChecks} />
    </>
  );
}
