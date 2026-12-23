import { cleanup, render, screen } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MediaWorkspaceContent } from "../components/MediaWorkspaceContent";

vi.mock("../features/image-clusters", async () => {
  const { ImageClusterWorkspace } = await import("../features/image-clusters/components/ImageClusterWorkspace");
  return { LazyImageClusterWorkspace: ImageClusterWorkspace };
});

type MediaWorkspaceContentProps = ComponentProps<typeof MediaWorkspaceContent>;

function makeProps(overrides: Partial<MediaWorkspaceContentProps> = {}): MediaWorkspaceContentProps {
  return {
    error: "",
    thumbnailCoverage: null,
    coverage: null,
    metadataCoverage: null,
    activeJobs: [],
    centerMode: "cluster",
    imageClusters: {
      clusterResult: null,
      clusterJob: null,
      clusterBusy: false,
      clusterError: "",
      clusterTightness: "standard",
      expandedClusterIds: [],
      clusterPages: {},
      singletonPage: null,
      selectedClusterId: null,
      setClusterTightnessAndRestart: vi.fn(),
      refreshClusterAnalysis: vi.fn(),
      loadClusterPage: vi.fn(),
      loadSingletonPage: vi.fn(),
      toggleClusterExpanded: vi.fn(),
      setSelectedClusterId: vi.fn(),
      backfillMissingVectorsForCurrentScope: vi.fn(),
    },
    imageLoupe: {},
    selected: null,
    visibleAssets: [],
    totalAssets: 0,
    viewMode: "browse",
    thumbnailColumns: 6,
    showAdjustedThumbnails: false,
    thumbnailReloadToken: 0,
    isLibraryWorkspace: true,
    onCloseLoupe: vi.fn(),
    onOpenClusterAsset: vi.fn(),
    onBackToGrid: vi.fn(),
    onPrevious: vi.fn(),
    onNext: vi.fn(),
    onSelect: vi.fn(),
    onOpen: vi.fn(),
    onSimilar: vi.fn(),
    onNearEnd: vi.fn(),
    onOpenInExplorer: vi.fn(),
    ...overrides,
  } as unknown as MediaWorkspaceContentProps;
}

afterEach(() => {
  cleanup();
});

describe("MediaWorkspaceContent", () => {
  it("deduplicates matching global and cluster errors in cluster mode", () => {
    const message = "本地编目库尚未打开";
    const { container } = render(
      <MediaWorkspaceContent
        {...makeProps({
          error: message,
          imageClusters: {
            ...makeProps().imageClusters,
            clusterError: message,
          },
        })}
      />,
    );

    expect(container.querySelector(".error-banner")).toBeNull();
    expect(screen.getAllByText(message)).toHaveLength(1);
  });

  it("keeps the global banner when a cluster error is different", () => {
    const { container } = render(
      <MediaWorkspaceContent
        {...makeProps({
          error: "本地编目库尚未打开",
          imageClusters: {
            ...makeProps().imageClusters,
            clusterError: "聚类任务刷新失败",
          },
        })}
      />,
    );

    expect(container.querySelector(".error-banner")?.textContent).toBe("本地编目库尚未打开");
    expect(screen.getByText("聚类任务刷新失败")).toBeTruthy();
  });
});
