import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { GridView } from "../components/GalleryGrid";
import { makeAsset } from "./componentTestFactories";

vi.mock("../components/ThumbnailPreview", () => ({
  ThumbnailPreview: ({ asset, preferAdjustedPreview }: { asset: { asset_id: string }; preferAdjustedPreview?: boolean }) => (
    <span data-testid={`thumb-${asset.asset_id}`} data-adjusted={preferAdjustedPreview ? "true" : "false"} />
  ),
}));

class MockResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

if (!globalThis.ResizeObserver) {
  globalThis.ResizeObserver = MockResizeObserver as unknown as typeof ResizeObserver;
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function renderGrid(score?: number) {
  render(
    <GridView
      assets={[makeAsset({ asset_id: "asset-score", score })]}
      totalAssets={1}
      columnsPerRow={1}
      thumbnailReloadToken={0}
      onSelect={vi.fn()}
      onOpen={vi.fn()}
      onSimilar={vi.fn()}
      onOpenInExplorer={vi.fn()}
    />,
  );
}

describe("GalleryGrid search score badges", () => {
  it("shows rounded cosine similarity percent when a search score is present", () => {
    renderGrid(0.874);

    expect(screen.getByLabelText("余弦相似度 87%").textContent).toBe("87%");
  });

  it("does not show a similarity badge during normal browsing", () => {
    renderGrid();

    expect(screen.queryByLabelText(/余弦相似度/)).toBeNull();
  });

  it("passes the adjusted thumbnail preference to visible tiles", () => {
    render(
      <GridView
        assets={[makeAsset({ asset_id: "adjusted-grid", relative_path: "Day1/adjusted.jpg" })]}
        totalAssets={1}
        columnsPerRow={1}
        preferAdjustedPreview
        thumbnailReloadToken={0}
        onSelect={vi.fn()}
        onOpen={vi.fn()}
        onSimilar={vi.fn()}
        onOpenInExplorer={vi.fn()}
      />,
    );

    expect(screen.getByTestId("thumb-adjusted-grid").getAttribute("data-adjusted")).toBe("true");
  });
});

describe("GalleryGrid selection visibility", () => {
  it("scrolls the virtual grid to the selected asset", async () => {
    const assets = Array.from({ length: 20 }, (_, index) =>
      makeAsset({ asset_id: `asset-${index}`, relative_path: `Day1/image-${index}.jpg` }),
    );
    const { container } = render(
      <GridView
        assets={assets}
        totalAssets={assets.length}
        selectedId="asset-15"
        columnsPerRow={3}
        thumbnailReloadToken={0}
        onSelect={vi.fn()}
        onOpen={vi.fn()}
        onSimilar={vi.fn()}
        onOpenInExplorer={vi.fn()}
      />,
    );

    const viewport = container.querySelector(".asset-grid-viewport") as HTMLDivElement;
    await waitFor(() => expect(viewport.scrollTop).toBeGreaterThan(0));
  });

  it("uses a full-height virtual scroll area so the last row is reachable", () => {
    const assets = Array.from({ length: 25 }, (_, index) =>
      makeAsset({ asset_id: `asset-${index}`, relative_path: `Day1/image-${index}.jpg` }),
    );
    const { container } = render(
      <GridView
        assets={assets}
        totalAssets={assets.length}
        selectedId="asset-24"
        columnsPerRow={5}
        thumbnailReloadToken={0}
        onSelect={vi.fn()}
        onOpen={vi.fn()}
        onSimilar={vi.fn()}
        onOpenInExplorer={vi.fn()}
      />,
    );

    const scrollArea = container.querySelector(".asset-grid-scrollarea") as HTMLElement;
    expect(scrollArea).toBeTruthy();
    expect(parseFloat(scrollArea.style.height)).toBeGreaterThan(5 * 160);
  });
});
