import { Image as ImageIcon } from "lucide-react";
import { PanelHeader } from "../PanelHeader";
import type { LibraryFiltersPanelProps } from "./types";

export function LeftSidebarLibraryFilters(props: LibraryFiltersPanelProps) {
  return (
    <section className="panel">
      <PanelHeader icon={<ImageIcon size={15} />} title="媒体类型" />
      <div className="media-type-toggle-group">
        <button className={props.selectedMediaTypes.includes("image") ? "active" : ""} onClick={() => props.toggleMediaType("image")} aria-pressed={props.selectedMediaTypes.includes("image")}>
          图片
        </button>
        <button className={props.selectedMediaTypes.includes("video") ? "active" : ""} onClick={() => props.toggleMediaType("video")} aria-pressed={props.selectedMediaTypes.includes("video")}>
          视频
        </button>
      </div>
    </section>
  );
}
