import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TopBar } from "../components/TopBar";

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function renderTopBar(overrides: Partial<Parameters<typeof TopBar>[0]> = {}) {
  const props = {
    workspaceModule: "library" as const,
    setWorkspaceModule: vi.fn(),
    importSurface: "image" as const,
    setImportSurface: vi.fn(),
    librarySurface: "browse" as const,
    setLibrarySurface: vi.fn(),
    refreshStorageSummary: vi.fn(),
    isMediaWorkspace: true,
    isLibraryWorkspace: true,
    filterBarCollapsed: false,
    setFilterBarCollapsed: vi.fn(),
    currentLocationTitle: "图库",
    libraryCount: 12,
    query: "",
    setQuery: vi.fn(),
    textSearch: vi.fn(),
    searchBusy: false,
    activeListingViewLabel: "",
    saveCurrentListingView: vi.fn(),
    clearCurrentListingView: vi.fn(),
    clusterBusy: false,
    hasClusterResult: false,
    clusterDisabledReason: "",
    clusterVectorHint: "",
    clusterVectorHintLabel: "",
    startClusterAnalysis: vi.fn(),
    retentionPercent: 40,
    setRetentionPercent: vi.fn(),
    thumbnailColumns: 6,
    setThumbnailColumns: vi.fn(),
    sortBy: "shot_at" as const,
    setSortBy: vi.fn(),
    sortDir: "desc" as const,
    setSortDir: vi.fn(),
    facets: null,
    cameraModelFilter: { include: [], exclude: [] },
    setCameraModelFilter: vi.fn(),
    lensModelFilter: { include: [], exclude: [] },
    setLensModelFilter: vi.fn(),
    fileFormatFilter: { include: [], exclude: [] },
    setFileFormatFilter: vi.fn(),
    shotYearFilter: { include: [], exclude: [] },
    setShotYearFilter: vi.fn(),
    shotMonthFilter: { include: [], exclude: [] },
    setShotMonthFilter: vi.fn(),
    shotDayFilter: { include: [], exclude: [] },
    setShotDayFilter: vi.fn(),
    clearFilters: vi.fn(),
    ...overrides,
  };
  render(<TopBar {...props} />);
  return props;
}

describe("TopBar cluster graph entry", () => {
  it("starts image cluster analysis from the library secondary navigation", () => {
    const props = renderTopBar();

    fireEvent.click(screen.getByRole("button", { name: /聚类整理/ }));

    expect(props.setWorkspaceModule).toHaveBeenCalledWith("library");
    expect(props.setLibrarySurface).toHaveBeenCalledWith("cluster");
    expect(props.startClusterAnalysis).toHaveBeenCalledTimes(1);
  });

  it("disables the cluster entry while a cluster job is being created", () => {
    renderTopBar({ clusterBusy: true });

    const button = screen.getByRole("button", { name: /分析中/ }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(button.title).toBe("正在创建或刷新聚类图谱");
    expect(button.getAttribute("aria-busy")).toBe("true");
  });

  it("keeps the cluster entry in the library secondary navigation when a result exists", () => {
    const props = renderTopBar({ hasClusterResult: true });

    fireEvent.click(screen.getByRole("button", { name: /聚类整理/ }));

    expect(props.startClusterAnalysis).toHaveBeenCalledTimes(1);
  });

  it("disables the cluster entry when the current filter contains only videos", () => {
    renderTopBar({ clusterDisabledReason: "聚类图谱只分析图片" });

    const button = screen.getByRole("button", { name: /聚类整理/ }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(button.title).toBe("聚类图谱只分析图片");
  });

  it("shows a lightweight missing-vector hint for clustering", () => {
    renderTopBar({
      clusterVectorHint: "当前可见图片中有 3 / 10 张缺向量，聚类时会跳过。",
      clusterVectorHintLabel: "缺向量 3/10",
    });

    expect(screen.getByText("缺向量 3/10")).toBeTruthy();
    expect(screen.getByRole("button", { name: /聚类整理/ }).title).toBe("当前可见图片中有 3 / 10 张缺向量，聚类时会跳过。");
  });

  it("shows import surfaces under the import module", () => {
    const props = renderTopBar({ workspaceModule: "import", isLibraryWorkspace: false });

    fireEvent.click(screen.getByRole("button", { name: "视频导入" }));

    expect(screen.getByRole("button", { name: "导入" }).className).toContain("active");
    expect(props.setImportSurface).toHaveBeenCalledWith("video");
  });

  it("does not render the adjusted thumbnail toggle in the top toolbar", () => {
    renderTopBar();

    expect(screen.queryByText("调整缩略图")).toBeNull();
  });
});
