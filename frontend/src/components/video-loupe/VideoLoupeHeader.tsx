import { X } from "lucide-react";
import type { Asset } from "../../types";
import { formatBytes, formatTimecode } from "../../utils/formatting";
import { basename } from "../../utils/gallery";

type VideoLoupeHeaderProps = {
  asset: Asset;
  onClose: () => void;
};

export function VideoLoupeHeader({ asset, onClose }: VideoLoupeHeaderProps) {
  return (
    <header className="loupe-topbar">
      <div>
        <strong>{asset.segment_label || basename(asset.relative_path)}</strong>
        <span>
          {asset.file_format.toUpperCase()} / {formatBytes(asset.size_bytes)}
          {asset.segment_type === "video_keyframe" ? ` / ${formatTimecode(asset.start_ms)}-${formatTimecode(asset.end_ms)}` : ""}
        </span>
      </div>
      <button title="关闭" onClick={onClose}>
        <X size={18} />
      </button>
    </header>
  );
}
