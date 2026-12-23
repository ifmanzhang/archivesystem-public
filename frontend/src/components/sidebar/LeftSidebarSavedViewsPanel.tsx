import type React from "react";
import { Bookmark, Clock, FileQuestion, ImageOff, Layers, Pencil, SearchCheck, Sparkles, Trash2, X } from "lucide-react";
import { PanelHeader } from "../PanelHeader";
import { quickViewLabel } from "../../hooks/useSavedViews";
import type { QuickView } from "../../types";
import type { SavedViewsPanelProps } from "./types";

const QUICK_VIEW_ICONS: Record<string, React.ReactNode> = {
  recent_imports: <Clock size={14} />,
  missing_thumbnails: <ImageOff size={14} />,
  missing_exif: <FileQuestion size={14} />,
  missing_vectors: <Sparkles size={14} />,
  missing_files: <FileQuestion size={14} />,
};

export function LeftSidebarSavedViewsPanel(props: SavedViewsPanelProps) {
  return (
    <section className="panel saved-views-panel">
      <PanelHeader icon={<Bookmark size={15} />} title="视图" />
      <div className="saved-view-section">
        <div className="saved-view-section-title">快捷视图</div>
        <div className="saved-view-list">
          {props.quickViews.map((view) => (
            <button
              key={view.quick_view_id}
              className={props.activeListingView?.type === "quick" && props.activeListingView.id === view.quick_view_id ? "saved-view-row active" : "saved-view-row"}
              onClick={() => props.applyQuickView(view)}
            >
              {quickViewIcon(view)}
              <span>{quickViewLabel(view)}</span>
            </button>
          ))}
          {!props.quickViews.length && <span className="saved-view-empty">{props.savedViewsLoading ? "加载中" : "暂无快捷视图"}</span>}
        </div>
      </div>
      <div className="saved-view-section">
        <div className="saved-view-section-title">保存视图</div>
        <div className="saved-view-list">
          {props.savedViews.map((view) => (
            <div
              key={view.saved_view_id}
              className={props.activeListingView?.type === "saved" && props.activeListingView.id === view.saved_view_id ? "saved-view-row active with-actions" : "saved-view-row with-actions"}
            >
              <button className="saved-view-main" onClick={() => props.applySavedView(view)}>
                <SearchCheck size={14} />
                <span>{view.name}</span>
              </button>
              <button
                className="saved-view-icon"
                title="重命名"
                onClick={() => {
                  const name = window.prompt("保存视图名称", view.name)?.trim();
                  if (name) void props.renameSavedView(view, name);
                }}
              >
                <Pencil size={13} />
              </button>
              <button className="saved-view-icon" title="删除" onClick={() => void props.deleteSavedView(view)}>
                <Trash2 size={13} />
              </button>
            </div>
          ))}
          {!props.savedViews.length && <span className="saved-view-empty">{props.savedViewsLoading ? "加载中" : "暂无保存视图"}</span>}
        </div>
      </div>
      {props.activeListingView && (
        <button className="saved-view-clear" onClick={props.clearCurrentListingView}>
          <X size={14} />
          清除当前视图
        </button>
      )}
    </section>
  );
}

function quickViewIcon(view: QuickView) {
  return QUICK_VIEW_ICONS[view.quick_view_id] || <Layers size={14} />;
}
