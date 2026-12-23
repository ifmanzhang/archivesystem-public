import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ImageClustersController } from "../hooks/useImageClusters";
import {
  LazyClusterRightRailSummary,
  LazyImageClusterWorkspace,
  preloadImageClusterPresentation,
} from "../lazyPresentation";

const presentationState = vi.hoisted(() => ({ loadCount: 0 }));

vi.mock("../presentation", () => {
  presentationState.loadCount += 1;
  return {
    ImageClusterWorkspace: ({ onBackToGrid }: { onBackToGrid: () => void }) => (
      <button data-testid="loaded-cluster-workspace" onClick={onBackToGrid}>
        聚类工作台
      </button>
    ),
    ClusterRightRailSummary: () => <div data-testid="loaded-cluster-right-rail">聚类摘要</div>,
  };
});

afterEach(() => {
  cleanup();
});

describe("image cluster lazy presentation", () => {
  it("loads the shared presentation once and forwards workspace and rail props", async () => {
    const onBackToGrid = vi.fn();
    const imageClusters = {} as ImageClustersController;

    expect(presentationState.loadCount).toBe(0);
    const rendered = render(
      <LazyImageClusterWorkspace imageClusters={imageClusters} onBackToGrid={onBackToGrid} onOpenAsset={vi.fn()} />,
    );

    expect(screen.getByRole("status").textContent).toContain("正在加载聚类工作台");
    fireEvent.click(await screen.findByTestId("loaded-cluster-workspace"));
    expect(onBackToGrid).toHaveBeenCalledTimes(1);
    expect(presentationState.loadCount).toBe(1);

    rendered.rerender(<LazyClusterRightRailSummary imageClusters={imageClusters} />);
    expect(await screen.findByTestId("loaded-cluster-right-rail")).toBeTruthy();
    expect(presentationState.loadCount).toBe(1);
    expect(preloadImageClusterPresentation()).toBe(preloadImageClusterPresentation());
  });
});
