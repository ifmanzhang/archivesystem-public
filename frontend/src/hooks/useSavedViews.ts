import { useCallback, useEffect, useMemo, useState } from "react";
import { savedViewsApi, type SavedViewPayload } from "../api/savedViews";
import type { ActiveListingView, QuickView, SavedView } from "../types";

type UseSavedViewsOptions = {
  active: boolean;
  setError: (value: string) => void;
};

const QUICK_VIEW_LABELS: Record<string, string> = {
  recent_imports: "最近导入",
  missing_thumbnails: "缺缩略图",
  missing_exif: "RAW 缺 EXIF",
  missing_vectors: "缺向量",
  missing_files: "缺文件",
};

export function quickViewLabel(view: Pick<QuickView, "quick_view_id" | "name">) {
  return QUICK_VIEW_LABELS[view.quick_view_id] || view.name;
}

export function useSavedViews({ active, setError }: UseSavedViewsOptions) {
  const [savedViews, setSavedViews] = useState<SavedView[]>([]);
  const [quickViews, setQuickViews] = useState<QuickView[]>([]);
  const [activeView, setActiveView] = useState<ActiveListingView>(null);
  const [savedViewsLoading, setSavedViewsLoading] = useState(false);

  const refreshSavedViews = useCallback(async () => {
    if (!active) return;
    setSavedViewsLoading(true);
    try {
      const response = await savedViewsApi.savedViews();
      setSavedViews(response.items);
      setQuickViews(response.quick_views);
    } catch (err) {
      setError(err instanceof Error ? err.message : "刷新保存视图失败");
    } finally {
      setSavedViewsLoading(false);
    }
  }, [active, setError]);

  useEffect(() => {
    void refreshSavedViews();
  }, [refreshSavedViews]);

  const savedViewId = activeView?.type === "saved" ? activeView.id : "";
  const quickViewId = activeView?.type === "quick" ? activeView.id : "";
  const activeViewLabel = activeView?.name || "";

  async function createSavedView(payload: SavedViewPayload) {
    const created = await savedViewsApi.createSavedView(payload);
    setSavedViews((current) => [created, ...current.filter((item) => item.saved_view_id !== created.saved_view_id)]);
    setActiveView({ type: "saved", id: created.saved_view_id, name: created.name });
    return created;
  }

  async function renameSavedView(savedView: SavedView, name: string) {
    const updated = await savedViewsApi.renameSavedView(savedView.saved_view_id, name);
    setSavedViews((current) => current.map((item) => (item.saved_view_id === updated.saved_view_id ? updated : item)));
    setActiveView((current) => (current?.type === "saved" && current.id === updated.saved_view_id ? { ...current, name: updated.name } : current));
  }

  async function deleteSavedView(savedView: SavedView) {
    await savedViewsApi.deleteSavedView(savedView.saved_view_id);
    setSavedViews((current) => current.filter((item) => item.saved_view_id !== savedView.saved_view_id));
    setActiveView((current) => (current?.type === "saved" && current.id === savedView.saved_view_id ? null : current));
  }

  const queryParams = useMemo(
    () => ({
      saved_view_id: savedViewId || undefined,
      quick_view_id: quickViewId || undefined,
    }),
    [quickViewId, savedViewId],
  );

  return {
    savedViews,
    quickViews,
    activeView,
    activeViewLabel,
    savedViewId,
    quickViewId,
    savedViewsLoading,
    savedViewQueryParams: queryParams,
    refreshSavedViews,
    setActiveView,
    createSavedView,
    renameSavedView,
    deleteSavedView,
  };
}
