import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { DirectoryRoot } from "../components/DirectoryTree";
import type { LibraryRootTree } from "../types";

function makeRoot(): LibraryRootTree {
  return {
    root_id: "root-1",
    display_name: "Root",
    root_path: "",
    sidecar_path: "",
    status: "online",
    created_at: "2026-01-01T00:00:00Z",
    asset_count: 3,
    tree: {
      name: "Root",
      path: "",
      asset_count: 3,
      children: [
        { name: "Day 1", path: "Day 1", asset_count: 2, children: [] },
        { name: "Day 2", path: "Day 2", asset_count: 1, children: [] },
      ],
    },
  };
}

describe("DirectoryTree multi-select regressions", () => {
  it("uses click modifiers for multi-select while selected folders stay highlighted", async () => {
    const user = userEvent.setup();
    const root = makeRoot();
    const onFolderClick = vi.fn();

    render(
      <DirectoryRoot
        mode="library"
        root={root}
        selectedRootId="root-1"
        selectedFolderPath="Day 1"
        selectedFolders={[
          { root_id: "root-1", folder_path: "Day 1" },
          { root_id: "root-1", folder_path: "Day 2" },
        ]}
        onFolderClick={onFolderClick}
        onBackfillThumbnails={vi.fn()}
        onBackfillEmbeddings={vi.fn()}
        onProcessVideos={vi.fn()}
        onProcessVideoStage={vi.fn()}
        onLocate={vi.fn()}
        onFilenameRelink={vi.fn()}
        onHashRelink={vi.fn()}
        onDelete={vi.fn()}
        onOpenInExplorer={vi.fn()}
      />,
    );

    expect(screen.getByText("Day 1").closest(".directory-row")?.classList.contains("selected")).toBe(true);
    expect(screen.getByText("Day 2").closest(".directory-row")?.classList.contains("selected")).toBe(true);

    await user.click(screen.getByText("Day 1"));
    await user.keyboard("{Control>}");
    await user.click(screen.getByText("Day 2"));
    await user.keyboard("{/Control}");

    expect(onFolderClick).toHaveBeenNthCalledWith(1, expect.objectContaining({ ctrlKey: false, shiftKey: false }), root, "Day 1");
    expect(onFolderClick).toHaveBeenNthCalledWith(2, expect.objectContaining({ ctrlKey: true }), root, "Day 2");
  });
});
