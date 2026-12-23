import { AlertTriangle, X } from "lucide-react";
import type { VideoProxyCacheSnapshot } from "../hooks/useVideoProxyCacheWarning";
import { formatBytes } from "../../../utils/formatting";

export type VideoProxyCacheWarningProps = {
  warning: VideoProxyCacheSnapshot | null;
  onOpenStorage: () => void;
  onSnoozeToday: () => void;
  onDismiss: () => void;
};

export function VideoProxyCacheWarning({ warning, onOpenStorage, onSnoozeToday, onDismiss }: VideoProxyCacheWarningProps) {
  if (!warning) return null;
  return (
    <aside className="video-proxy-cache-warning" role="status" aria-live="polite">
      <AlertTriangle size={18} />
      <div>
        <strong>视频代理缓存已超过 10GB</strong>
        <span>
          当前约 {formatBytes(warning.totalBytes)}，其中持久代理 {formatBytes(warning.persistentBytes)}
          {warning.tempBytes ? `，临时代理 ${formatBytes(warning.tempBytes)}` : ""}
          {warning.legacyBytes ? `，孤儿代理 ${formatBytes(warning.legacyBytes)}` : ""}。
        </span>
      </div>
      <button onClick={onOpenStorage}>去数据管理</button>
      <button onClick={onSnoozeToday}>今天不再提醒</button>
      <button className="icon-button" title="关闭" aria-label="关闭视频代理缓存提醒" onClick={onDismiss}>
        <X size={16} />
      </button>
    </aside>
  );
}
