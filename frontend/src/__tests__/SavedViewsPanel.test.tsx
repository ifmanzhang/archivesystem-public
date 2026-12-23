import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LeftSidebarSavedViewsPanel } from "../components/sidebar/LeftSidebarSavedViewsPanel";
import type { QuickView, SavedView } from "../types";

const quickViews: QuickView[] = [
  { quick_view_id: "recent_imports", name: "Recent imports", description: "", sort_by: "updated_at", sort_dir: "desc" },
  { quick_view_id: "missing_thumbnails", name: "Missing thumbnails", description: "", sort_by: "updated_at", sort_dir: "asc" },
];

const savedViews: SavedView[] = [
  {
    saved_view_id: "view-1",
    name: "RAW 筛选",
    kind: "saved_search",
    query_json: { file_format_include: ["dng"] },
    sort_by: "shot_at",
    sort_dir: "desc",
    created_at: "2026-01-01 00:00:00",
    updated_at: "2026-01-01 00:00:00",
  },
];

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("LeftSidebarSavedViewsPanel", () => {
  it("applies quick and saved views from the library sidebar", async () => {
    const user = userEvent.setup();
    const applyQuickView = vi.fn();
    const applySavedView = vi.fn();

    render(
      <LeftSidebarSavedViewsPanel
        quickViews={quickViews}
        savedViews={savedViews}
        activeListingView={null}
        savedViewsLoading={false}
        applyQuickView={applyQuickView}
        applySavedView={applySavedView}
        clearCurrentListingView={vi.fn()}
        renameSavedView={vi.fn()}
        deleteSavedView={vi.fn()}
      />,
    );

    await user.click(screen.getByText("最近导入"));
    await user.click(screen.getByText("RAW 筛选"));

    expect(applyQuickView).toHaveBeenCalledWith(quickViews[0]);
    expect(applySavedView).toHaveBeenCalledWith(savedViews[0]);
  });

  it("renames, deletes, and clears the active saved view", async () => {
    const user = userEvent.setup();
    const renameSavedView = vi.fn().mockResolvedValue(undefined);
    const deleteSavedView = vi.fn().mockResolvedValue(undefined);
    const clearCurrentListingView = vi.fn();
    vi.spyOn(window, "prompt").mockReturnValue("新名字");

    render(
      <LeftSidebarSavedViewsPanel
        quickViews={quickViews}
        savedViews={savedViews}
        activeListingView={{ type: "saved", id: "view-1", name: "RAW 筛选" }}
        savedViewsLoading={false}
        applyQuickView={vi.fn()}
        applySavedView={vi.fn()}
        clearCurrentListingView={clearCurrentListingView}
        renameSavedView={renameSavedView}
        deleteSavedView={deleteSavedView}
      />,
    );

    await user.click(screen.getByTitle("重命名"));
    await user.click(screen.getByTitle("删除"));
    await user.click(screen.getByText("清除当前视图"));

    expect(renameSavedView).toHaveBeenCalledWith(savedViews[0], "新名字");
    expect(deleteSavedView).toHaveBeenCalledWith(savedViews[0]);
    expect(clearCurrentListingView).toHaveBeenCalledTimes(1);
  });
});
