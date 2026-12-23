import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ClusterGraphView } from "../components/ClusterGraphView";
import type { ImageClusterJob, ImageClusterResult } from "../models";
import { makeAsset } from "../../../__tests__/componentTestFactories";

vi.mock("../../../components/ThumbnailPreview", () => ({
  ThumbnailPreview: ({ asset }: { asset: { asset_id: string } }) => <span data-testid={`cluster-thumb-${asset.asset_id}`} />,
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function makeClusterJob(overrides: Partial<ImageClusterJob> = {}): ImageClusterJob {
  return {
    job_id: "cluster-job-1",
    root_id: "root-1",
    status: "completed",
    scan_phase: "result_ready",
    run_id: null,
    tightness: "standard",
    similarity_profile: null,
    algorithm_mode: "exact",
    result_ready: true,
    result_path: null,
    total_images: 4,
    vector_images: 3,
    missing_vectors: 1,
    clustered_images: 2,
    singleton_images: 1,
    cluster_count: 1,
    error_message: null,
    progress: {},
    ...overrides,
  };
}

function makeClusterResult(): ImageClusterResult {
  const representative = makeAsset({ asset_id: "asset-a", relative_path: "Day1/a.jpg", file_format: "jpg" });
  const member = makeAsset({ asset_id: "asset-b", relative_path: "Day1/b.arw", file_format: "arw" });
  const singleton = makeAsset({ asset_id: "asset-c", relative_path: "Day1/c.jpg" });
  const job = makeClusterJob();
  return {
    job,
    run_id: null,
    generated_at: "2026-01-01T00:00:00Z",
    scope_label: "当前目录 Day1",
    scope_hash: "hash",
    model_id: "model",
    qdrant_collection: "collection",
    tightness: "standard",
    similarity_profile: null,
    feature_availability: [],
    weighted_similarity_summary: null,
    missing_vector_policy: null,
    large_scope_policy: null,
    algorithm_mode: "exact",
    stale: null,
    total_images: 4,
    vector_images: 3,
    missing_vectors: 1,
    clustered_images: 2,
    singleton_images: 1,
    cluster_count: 1,
    clusters: [
      {
        cluster_id: "cluster-1",
        group_id: null,
        canonical_group_id: null,
        label: "簇 1",
        size: 2,
        status: null,
        reviewed: null,
        collection_id: null,
        average_similarity: 0.91,
        max_similarity: 0.97,
        representative_asset_id: representative.asset_id,
        preview_nodes: [
          { asset: representative, role: "representative", similarity_to_representative: 1 },
          { asset: member, role: "member", similarity_to_representative: 0.9 },
        ],
        preview_edges: [{ source_asset_id: "asset-a", target_asset_id: "asset-b", similarity: 0.97 }],
        edge_count: 1,
      },
    ],
    singletons: {
      count: 1,
      preview_nodes: [{ asset: singleton, role: "singleton", similarity_to_representative: null }],
    },
    map_layout: { method: "umap", random_seed: 42, coordinate_space: "unit_cube", point_count: 3 },
    map_nodes: [
      { asset_id: representative.asset_id, cluster_id: "cluster-1", role: "representative", asset: representative, x: 0.2, y: 0.3, z: 0.72, similarity_to_representative: 1 },
      { asset_id: member.asset_id, cluster_id: "cluster-1", role: "member", asset: member, x: 0.34, y: 0.44, z: 0.6, similarity_to_representative: 0.9 },
      { asset_id: singleton.asset_id, cluster_id: null, role: "singleton", asset: singleton, x: 0.82, y: 0.72, z: 0.18, similarity_to_representative: null },
    ],
    map_edges: [{ cluster_id: "cluster-1", source_asset_id: representative.asset_id, target_asset_id: member.asset_id, similarity: 0.97 }],
    warnings: [],
  };
}

function renderClusterView(overrides: Partial<Parameters<typeof ClusterGraphView>[0]> = {}) {
  const props = {
    result: makeClusterResult(),
    job: makeClusterJob(),
    busy: false,
    error: "",
    tightness: "standard" as const,
    expandedClusterIds: [],
    clusterPages: {},
    singletonPage: null,
    selectedClusterId: null,
    onTightnessChange: vi.fn(),
    onRefresh: vi.fn(),
    onBackToGrid: vi.fn(),
    onOpenAsset: vi.fn(),
    onLoadClusterPage: vi.fn(),
    onLoadSingletonPage: vi.fn(),
    onToggleCluster: vi.fn(),
    onSelectCluster: vi.fn(),
    onBackfillMissingVectors: vi.fn(),
    ...overrides,
  };
  const rendered = render(<ClusterGraphView {...props} />);
  return { ...props, ...rendered };
}

describe("ClusterGraphView", () => {
  it("shows cluster stats, missing vector action, and node thumbnails", () => {
    const props = renderClusterView();

    expect(screen.getByText("聚类图谱")).toBeTruthy();
    expect(screen.getByText("相似簇")).toBeTruthy();
    expect(screen.getByText("缺向量")).toBeTruthy();
    expect(screen.getByText("簇 1")).toBeTruthy();
    expect(screen.getByText("预览格式 JPG 1 / ARW 1")).toBeTruthy();
    expect(screen.getByText("代表图是当前簇中最接近加权中心的图片，仅用于快速识别这一组。")).toBeTruthy();
    expect(screen.getByText("相似连接")).toBeTruthy();
    expect(screen.getByText("当前簇内部最强关系摘要")).toBeTruthy();
    expect(screen.getByText(/生成时间/)).toBeTruthy();
    expect(screen.getByText("本次实际参与 3 / 4 张；补齐向量后可把剩余 1 张纳入下一次分析。")).toBeTruthy();
    expect(screen.getByText("生成缺失向量只会补建索引向量，不会移动、删除或标记素材。")).toBeTruthy();
    expect(screen.getByTestId("cluster-thumb-asset-a")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /生成缺失向量/ }));
    expect(props.onBackfillMissingVectors).toHaveBeenCalledTimes(1);
  });

  it("shows cluster result warnings", () => {
    renderClusterView({
      result: {
        ...makeClusterResult(),
        warnings: ["有 1 张图片的向量维度与当前模型不一致，已跳过。", "有 1 张图片有向量记录，但 Qdrant 向量点不可读取，已按缺向量跳过。"],
      },
    });

    expect(screen.getAllByText("聚类提示")).toHaveLength(1);
    expect(screen.getByText("2 条")).toBeTruthy();
    expect(screen.getByText("有 1 张图片的向量维度与当前模型不一致，已跳过。")).toBeTruthy();
    expect(screen.getByText("有 1 张图片有向量记录，但 Qdrant 向量点不可读取，已按缺向量跳过。")).toBeTruthy();
  });

  it("shows running progress counts when available", () => {
    const { container } = renderClusterView({
      result: null,
      busy: true,
      job: makeClusterJob({
        status: "running",
        scan_phase: "vector_loading",
        result_ready: false,
        cluster_count: 0,
        singleton_images: 0,
        progress: { processed: 12, total: 40 },
      }),
    });

    expect(screen.getByText("正在读取图像向量")).toBeTruthy();
    expect(screen.getByText("12 / 40 张")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("12 / 40 张");
    expect(container.querySelector(".cluster-stats")?.textContent).toContain("相似簇计算中");
    expect(container.querySelector(".cluster-stats")?.textContent).toContain("未成簇计算中");
  });

  it("hides completed result panels while a cluster job is running", () => {
    const runningJob = makeClusterJob({
      status: "running",
      scan_phase: "vector_loading",
      result_ready: false,
      progress: { processed: 12, total: 40 },
    });
    renderClusterView({
      busy: true,
      job: runningJob,
      result: {
        ...makeClusterResult(),
        job: runningJob,
        stale: true,
        warnings: ["旧结果提示"],
      },
    });

    expect(screen.getByText("正在读取图像向量")).toBeTruthy();
    expect(screen.queryByText("簇 1")).toBeNull();
    expect(screen.queryByRole("button", { name: /未成簇/ })).toBeNull();
    expect(screen.queryByText("旧结果提示")).toBeNull();
    expect(screen.queryByText("聚类结果可能已过期")).toBeNull();
    expect(screen.queryByRole("button", { name: /生成缺失向量/ })).toBeNull();
  });

  it("offers a start action when no cluster result exists yet", () => {
    const props = renderClusterView({ result: null, job: null });

    expect(screen.getByText("尚未生成聚类图谱")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "开始分析" }));

    expect(props.onRefresh).toHaveBeenCalledTimes(1);
  });

  it("uses backend phase labels when provided", () => {
    renderClusterView({
      result: null,
      busy: true,
      job: makeClusterJob({
        status: "running",
        scan_phase: "clustering_exact",
        result_ready: false,
        progress: { phase_label: "正在生成预览图谱", processed: 3, total: 8 },
      }),
    });

    expect(screen.getByText("正在生成预览图谱")).toBeTruthy();
    expect(screen.queryByText("正在计算相似簇")).toBeNull();
  });

  it("restarts with a different tightness and expands cluster pages", () => {
    const props = renderClusterView();

    expect((screen.getByRole("button", { name: "标准" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByRole("button", { name: "标准" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "宽松" }));
    expect(props.onTightnessChange).toHaveBeenCalledWith("loose");

    fireEvent.click(screen.getByRole("button", { name: /展开此簇/ }));
    expect(props.onSelectCluster).toHaveBeenCalledWith("cluster-1");
    expect(props.onSelectCluster).toHaveBeenCalledTimes(1);
    expect(props.onLoadClusterPage).toHaveBeenCalledWith("cluster-1", 1, 80);
    expect(props.onToggleCluster).toHaveBeenCalledWith("cluster-1");
  });

  it("switches to the three-dimensional scene without starting a new analysis", () => {
    const props = renderClusterView();

    fireEvent.click(screen.getByRole("button", { name: /三维聚类空间/ }));

    expect(screen.getByRole("region", { name: "三维聚类空间" })).toBeTruthy();
    expect(screen.getByText(/UMAP 降维/)).toBeTruthy();
    expect(screen.getByText("拖动空白处旋转空间；点击代表图选择簇，点击成员点打开图片。")).toBeTruthy();
    expect(screen.getByText(/拖动旋转 · Shift \+ 拖动平移 · 滚轮缩放/)).toBeTruthy();
    expect(props.onRefresh).not.toHaveBeenCalled();
    const nodeLayer = props.container.querySelector(".cluster-scene-node-layer");
    expect(nodeLayer?.querySelector(".cluster-map-node.member")).toBeTruthy();
    expect(nodeLayer?.querySelector(".cluster-map-node.singleton")).toBeTruthy();
    expect(nodeLayer?.querySelector(".cluster-map-node.representative")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "放大三维空间到 115%" }));
    expect(screen.getByText("115%")).toBeTruthy();

    const representativeMapNode = screen.getByRole("button", { name: /簇 1，代表图 a\.jpg，相似度 100%，深度 72%，选择此簇/ });
    expect(representativeMapNode.title).toContain("选择此簇");
    fireEvent.click(representativeMapNode);
    expect(props.onSelectCluster).toHaveBeenCalledWith("cluster-1");
    expect(props.onOpenAsset).not.toHaveBeenCalled();

    const memberMapNode = screen.getByRole("button", { name: /簇 1，成员 b\.arw，相似度 90%，深度 60%，打开图片/ });
    expect(memberMapNode.title).toContain("相似度 90%");
    expect(memberMapNode.title).toContain("打开图片");
    fireEvent.click(memberMapNode);
    expect(props.onSelectCluster).toHaveBeenCalledWith("cluster-1");
    expect(props.onOpenAsset).toHaveBeenCalledWith(expect.objectContaining({ asset_id: "asset-b" }));
  });

  it("orbits through presets and keyboard controls, then resets the camera", () => {
    renderClusterView();
    fireEvent.click(screen.getByRole("button", { name: /三维聚类空间/ }));

    const representative = screen.getByRole("button", { name: /簇 1，代表图 a\.jpg/ }) as HTMLButtonElement;
    const initialPosition = `${representative.style.left}:${representative.style.top}`;
    fireEvent.click(screen.getByRole("button", { name: "正面" }));
    expect(`${representative.style.left}:${representative.style.top}`).not.toBe(initialPosition);

    const scene = screen.getByRole("group", { name: "三维场景交互区" });
    scene.focus();
    fireEvent.keyDown(scene, { key: "ArrowRight" });
    fireEvent.keyDown(scene, { key: "+" });
    expect(screen.getByText("115%")).toBeTruthy();
    expect((screen.getByRole("button", { name: "重置三维空间到默认等距视角" }) as HTMLButtonElement).disabled).toBe(false);

    fireEvent.keyDown(scene, { key: "0" });
    expect(screen.getByText("100%")).toBeTruthy();
    expect(screen.getByRole("button", { name: "等距" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("supports pointer orbit, shift-pan, and wheel zoom", () => {
    renderClusterView();
    fireEvent.click(screen.getByRole("button", { name: /三维聚类空间/ }));
    const scene = screen.getByRole("group", { name: "三维场景交互区" });

    fireEvent.pointerDown(scene, { pointerId: 7, button: 0, clientX: 120, clientY: 120 });
    fireEvent.pointerMove(scene, { pointerId: 7, clientX: 190, clientY: 145 });
    expect(scene.className).toContain("dragging-orbit");
    fireEvent.pointerUp(scene, { pointerId: 7, clientX: 190, clientY: 145 });

    fireEvent.keyDown(scene, { key: "Shift" });
    fireEvent.pointerDown(scene, { pointerId: 8, button: 0, clientX: 180, clientY: 160 });
    fireEvent.pointerMove(scene, { pointerId: 8, clientX: 230, clientY: 190 });
    expect(scene.className).toContain("dragging-pan");
    fireEvent.pointerUp(scene, { pointerId: 8, clientX: 230, clientY: 190 });
    fireEvent.keyUp(scene, { key: "Shift" });

    fireEvent.wheel(scene, { deltaY: -120 });
    expect(screen.getByText("115%")).toBeTruthy();
  });

  it("explains when a clustered result has no three-dimensional layout", () => {
    renderClusterView({
      result: {
        ...makeClusterResult(),
        map_layout: null,
        map_nodes: [],
        map_edges: [],
      },
    });

    const mapButton = screen.getByRole("button", { name: /三维聚类空间不可用/ }) as HTMLButtonElement;
    expect(mapButton.disabled).toBe(true);
    expect(mapButton.title).toBe("三维聚类空间不可用：当前结果没有三维坐标，请重新分析生成空间布局");
    expect(screen.getByText("三维聚类空间暂不可用")).toBeTruthy();
    expect(screen.getByText("当前结果没有三维坐标；分组图谱仍可查看相似簇、展开成员和打开图片。")).toBeTruthy();
    expect(screen.getByText("如需要三维视图，请按当前设置重新分析以生成空间布局。")).toBeTruthy();
  });

  it("labels legacy two-dimensional results as a compatibility plane", () => {
    const legacyResult = makeClusterResult();
    renderClusterView({
      result: {
        ...legacyResult,
        map_layout: { ...legacyResult.map_layout!, coordinate_space: "unit_square" },
      },
    });

    fireEvent.click(screen.getByRole("button", { name: /三维聚类空间/ }));

    expect(screen.getByText(/兼容二维平面/)).toBeTruthy();
    expect(screen.getByText("这是旧版二维结果，已放在 Z 轴中间平面；重新分析可生成真实三维布局。")).toBeTruthy();
  });

  it("clears the selected cluster when opening a singleton map node", () => {
    const props = renderClusterView({ selectedClusterId: "cluster-1" });

    fireEvent.click(screen.getByRole("button", { name: /三维聚类空间/ }));
    fireEvent.click(screen.getByRole("button", { name: /未成簇，未成簇 c\.jpg，深度 18%，打开图片/ }));

    expect(props.onSelectCluster).toHaveBeenCalledWith(null);
    expect(props.onOpenAsset).toHaveBeenCalledWith(expect.objectContaining({ asset_id: "asset-c" }));
  });

  it("shows the selected cluster summary inside the map panel", () => {
    renderClusterView({ selectedClusterId: "cluster-1" });

    fireEvent.click(screen.getByRole("button", { name: /三维聚类空间/ }));

    expect(screen.getByText(/已选 簇 1 · 2 张 · 平均相似 91%/)).toBeTruthy();
  });

  it("limits dense map nodes until the user zooms in", () => {
    const base = makeClusterResult();
    const denseNodes = [
      ...(base.map_nodes || []),
      ...Array.from({ length: 950 }, (_, index) => ({
        asset_id: `dense-${index}`,
        cluster_id: "cluster-1",
        role: "member" as const,
        asset: null,
        x: (index % 31) / 30,
        y: Math.floor(index / 31) / 31,
        z: (index % 23) / 22,
        similarity_to_representative: 0.8,
      })),
    ];
    renderClusterView({
      result: {
        ...base,
        map_layout: { ...base.map_layout!, point_count: denseNodes.length },
        map_nodes: denseNodes,
      },
    });

    fireEvent.click(screen.getByRole("button", { name: /三维聚类空间/ }));

    expect(screen.getByText(/当前显示 900 \/ 953 个节点/)).toBeTruthy();
    expect(screen.getByText(/代表图会优先保留，隐藏的是部分成员点/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "放大三维空间到 115%" }));
    fireEvent.click(screen.getByRole("button", { name: "放大三维空间到 130%" }));

    expect(screen.queryByText(/当前显示/)).toBeNull();
  });

  it("explains when dense map nodes remain hidden at maximum zoom", () => {
    const base = makeClusterResult();
    const denseNodes = [
      ...(base.map_nodes || []),
      ...Array.from({ length: 1850 }, (_, index) => ({
        asset_id: `max-dense-${index}`,
        cluster_id: "cluster-1",
        role: "member" as const,
        asset: null,
        x: (index % 43) / 42,
        y: Math.floor(index / 43) / 43,
        z: (index % 29) / 28,
        similarity_to_representative: 0.8,
      })),
    ];
    renderClusterView({
      result: {
        ...base,
        map_layout: { ...base.map_layout!, point_count: denseNodes.length },
        map_nodes: denseNodes,
      },
    });

    fireEvent.click(screen.getByRole("button", { name: /三维聚类空间/ }));
    const zoomIn = screen.getByRole("button", { name: "放大三维空间到 115%" });
    for (let index = 0; index < 11; index += 1) {
      fireEvent.click(zoomIn);
    }

    expect(screen.getByText("250%")).toBeTruthy();
    expect(screen.getByText(/已达到缩放上限，仍隐藏 53 个节点；完整成员请在分组图谱中展开簇查看。/)).toBeTruthy();
  });

  it("disables spatial zoom controls when they reach their limits", () => {
    renderClusterView();

    fireEvent.click(screen.getByRole("button", { name: /三维聚类空间/ }));

    const zoomOut = screen.getByRole("button", { name: "缩小三维空间到 85%" }) as HTMLButtonElement;
    const zoomIn = screen.getByRole("button", { name: "放大三维空间到 115%" }) as HTMLButtonElement;
    const reset = screen.getByRole("button", { name: "三维空间已是默认等距视角" }) as HTMLButtonElement;
    expect(reset.disabled).toBe(true);

    for (let index = 0; index < 4; index += 1) {
      fireEvent.click(zoomOut);
    }
    expect(screen.getByText("65%")).toBeTruthy();
    expect(zoomOut.disabled).toBe(true);
    expect(zoomOut.getAttribute("aria-label")).toBe("已达到最小缩放 65%");
    expect(reset.disabled).toBe(false);
    expect(reset.getAttribute("aria-label")).toBe("重置三维空间到默认等距视角");

    fireEvent.click(reset);
    expect(screen.getByText("100%")).toBeTruthy();
    expect(reset.disabled).toBe(true);
    expect(reset.getAttribute("aria-label")).toBe("三维空间已是默认等距视角");

    for (let index = 0; index < 11; index += 1) {
      fireEvent.click(zoomIn);
    }
    expect(screen.getByText("250%")).toBeTruthy();
    expect(zoomIn.disabled).toBe(true);
    expect(zoomIn.getAttribute("aria-label")).toBe("已达到最大缩放 250%");
  });

  it("exposes a dedicated cluster select button", () => {
    const props = renderClusterView();
    const selectButton = screen.getByRole("button", { name: /簇 1，2 张，选择此簇/ });

    expect(selectButton.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(selectButton);

    expect(props.onSelectCluster).toHaveBeenCalledWith("cluster-1");
  });

  it("copies visible cluster relative paths", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(window.navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    const props = renderClusterView();

    fireEvent.click(screen.getByRole("button", { name: "簇 1，复制路径" }));

    await waitFor(() => expect(writeText).toHaveBeenCalledWith("Day1/a.jpg\nDay1/b.arw"));
    expect(screen.getByRole("button", { name: "簇 1，已复制路径" })).toBeTruthy();
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("已复制 2 条路径。"));
    expect(props.onSelectCluster).not.toHaveBeenCalled();
  });

  it("shows a copy failure message without selecting the cluster", async () => {
    const writeText = vi.fn().mockRejectedValue(new Error("clipboard denied"));
    Object.defineProperty(window.navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    const props = renderClusterView();

    fireEvent.click(screen.getByRole("button", { name: "簇 1，复制路径" }));

    await waitFor(() => expect(writeText).toHaveBeenCalledWith("Day1/a.jpg\nDay1/b.arw"));
    expect(screen.queryByRole("button", { name: /已复制/ })).toBeNull();
    await waitFor(() => expect(screen.getByText("复制路径失败，请稍后重试。")).toBeTruthy());
    expect(screen.getByRole("alert").textContent).toContain("复制路径失败，请稍后重试。");
    expect(props.onSelectCluster).not.toHaveBeenCalled();
  });

  it("clears previous copied feedback when a later copy fails", async () => {
    const writeText = vi.fn().mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error("clipboard denied"));
    Object.defineProperty(window.navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    renderClusterView();

    fireEvent.click(screen.getByRole("button", { name: "簇 1，复制路径" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("已复制 2 条路径。"));

    fireEvent.click(screen.getByRole("button", { name: "簇 1，已复制路径" }));

    await waitFor(() => expect(screen.getByText("复制路径失败，请稍后重试。")).toBeTruthy());
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.queryByRole("button", { name: /已复制/ })).toBeNull();
    expect(writeText).toHaveBeenCalledTimes(2);
  });

  it("clears copy feedback when the cluster job changes", async () => {
    const writeText = vi.fn().mockRejectedValue(new Error("clipboard denied"));
    Object.defineProperty(window.navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    const props = renderClusterView();

    fireEvent.click(screen.getByRole("button", { name: "簇 1，复制路径" }));

    await waitFor(() => expect(screen.getByText("复制路径失败，请稍后重试。")).toBeTruthy());
    const nextResult = {
      ...props.result!,
      job: {
        ...props.result!.job,
        job_id: "cluster-job-2",
      },
    };
    props.rerender(<ClusterGraphView {...props} result={nextResult} job={nextResult.job} />);

    expect(screen.queryByText("复制路径失败，请稍后重试。")).toBeNull();
  });

  it("loads singleton pages when the singleton section is opened", () => {
    const singletonPage = {
      job_id: "cluster-job-1",
      cluster_id: "singletons",
      page: 1,
      page_size: 1,
      total: 2,
      nodes: [
        {
          asset: makeAsset({ asset_id: "asset-d", relative_path: "Day1/d.jpg" }),
          role: "singleton" as const,
          similarity_to_representative: null,
        },
      ],
      edges: [],
    };
    const props = renderClusterView({ singletonPage });

    fireEvent.click(screen.getByRole("button", { name: /未成簇/ }));
    expect(screen.getByTestId("cluster-thumb-asset-d")).toBeTruthy();
    expect(screen.getByText("第 1 / 2 页 · 1-1 / 2 张")).toBeTruthy();
    const nextPageButton = screen.getByRole("button", { name: "未成簇，下一页，查看第 2 页（2-2 / 2 张）" });
    expect(nextPageButton.title).toBe("查看第 2 页（2-2 / 2 张）");
    fireEvent.click(nextPageButton);

    expect(props.onLoadSingletonPage).toHaveBeenCalledWith(2, 1);
  });

  it("copies visible singleton page relative paths", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(window.navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    const singletonPage = {
      job_id: "cluster-job-1",
      cluster_id: "singletons",
      page: 1,
      page_size: 80,
      total: 1,
      nodes: [
        {
          asset: makeAsset({ asset_id: "asset-d", relative_path: "Day1/d.jpg" }),
          role: "singleton" as const,
          similarity_to_representative: null,
        },
      ],
      edges: [],
    };
    renderClusterView({ singletonPage });

    fireEvent.click(screen.getByRole("button", { name: /未成簇/ }));
    expect(screen.getByText("未成簇表示当前阈值下没有并入相似簇的图片；这里只读展示，不移动、不删除、不标记素材。")).toBeTruthy();
    const copyButton = screen.getByRole("button", { name: "未成簇，复制当前页路径" });
    expect(copyButton.title).toBe("复制当前页 1 条未成簇路径");
    fireEvent.click(copyButton);

    await waitFor(() => expect(writeText).toHaveBeenCalledWith("Day1/d.jpg"));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("已复制 1 条当前页未成簇路径。"));
  });

  it("orders expanded cluster members by representative and similarity", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(window.navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    const clusterPage = {
      job_id: "cluster-job-1",
      cluster_id: "cluster-1",
      page: 1,
      page_size: 80,
      total: 3,
      nodes: [
        {
          asset: makeAsset({ asset_id: "asset-low", relative_path: "Day1/low.jpg" }),
          role: "member" as const,
          similarity_to_representative: 0.72,
        },
        {
          asset: makeAsset({ asset_id: "asset-high", relative_path: "Day1/high.jpg" }),
          role: "member" as const,
          similarity_to_representative: 0.95,
        },
        {
          asset: makeAsset({ asset_id: "asset-rep", relative_path: "Day1/rep.jpg" }),
          role: "representative" as const,
          similarity_to_representative: 1,
        },
      ],
      edges: [],
    };
    renderClusterView({
      expandedClusterIds: ["cluster-1"],
      clusterPages: { "cluster-1": clusterPage },
    });

    fireEvent.click(screen.getByRole("button", { name: "簇 1，复制当前页路径" }));

    await waitFor(() => expect(writeText).toHaveBeenCalledWith("Day1/rep.jpg\nDay1/high.jpg\nDay1/low.jpg"));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("已复制 3 条当前页路径。"));
  });

  it("limits collapsed cluster previews to keep dense graph cards readable", () => {
    const previewNodes = Array.from({ length: 14 }, (_, index) => ({
      asset: makeAsset({ asset_id: `asset-${index + 1}`, relative_path: `Day1/${index + 1}.jpg` }),
      role: index === 0 ? ("representative" as const) : ("member" as const),
      similarity_to_representative: index === 0 ? 1 : 0.9 - index / 100,
    }));
    const result = {
      ...makeClusterResult(),
      clusters: [
        {
          ...makeClusterResult().clusters[0],
          size: 14,
          preview_nodes: previewNodes,
        },
      ],
    };
    renderClusterView({ result });

    expect(screen.getAllByTestId(/^cluster-thumb-asset-/)).toHaveLength(12);
    expect(screen.queryByTestId("cluster-thumb-asset-13")).toBeNull();
    expect(screen.getByText("当前只显示预览缩略图；还有 2 张，展开此簇查看。")).toBeTruthy();
    expect(screen.getByRole("button", { name: "簇 1，复制预览路径" }).title).toBe("折叠状态只复制当前预览的 12 条路径；展开后可复制当前页。");
  });

  it("selects the cluster before opening an asset node and returns to grid", () => {
    const props = renderClusterView();
    const representativeNode = screen.getByRole("button", { name: /打开 a\.jpg，代表图，相似度 100%/ });

    fireEvent.click(representativeNode);
    expect(props.onSelectCluster).toHaveBeenCalledWith("cluster-1");
    expect(props.onOpenAsset).toHaveBeenCalledWith(expect.objectContaining({ asset_id: "asset-a" }));

    fireEvent.click(screen.getByRole("button", { name: /返回网格/ }));
    expect(props.onBackToGrid).toHaveBeenCalledTimes(1);
  });

  it("clears the selected cluster before opening a singleton node", () => {
    const singletonPage = {
      job_id: "cluster-job-1",
      cluster_id: "singletons",
      page: 1,
      page_size: 80,
      total: 1,
      nodes: [
        {
          asset: makeAsset({ asset_id: "asset-d", relative_path: "Day1/d.jpg", file_format: "jpg" }),
          role: "singleton" as const,
          similarity_to_representative: null,
        },
      ],
      edges: [],
    };
    const props = renderClusterView({ selectedClusterId: "cluster-1", singletonPage });

    fireEvent.click(screen.getByRole("button", { name: /未成簇/ }));
    fireEvent.click(screen.getByRole("button", { name: /打开 d\.jpg，未成簇/ }));

    expect(props.onSelectCluster).toHaveBeenCalledWith(null);
    expect(props.onOpenAsset).toHaveBeenCalledWith(expect.objectContaining({ asset_id: "asset-d" }));
  });

  it("warns when a temporary cluster result is stale", () => {
    const props = renderClusterView({ result: { ...makeClusterResult(), stale: true } });

    expect(screen.getByText("聚类结果可能已过期")).toBeTruthy();
    expect(screen.getByText(/过期结果生成时间/)).toBeTruthy();
    expect(screen.getByText("重新分析只会重新计算图谱，不会移动、删除或标记任何素材。")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: /重新分析/ })[0]);
    expect(props.onRefresh).toHaveBeenCalledTimes(1);
  });

  it("shows failed cluster jobs without falling through to empty scope states", () => {
    const failedResult = {
      ...makeClusterResult(),
      job: {
        ...makeClusterJob(),
        status: "failed",
        scan_phase: "failed",
        result_ready: false,
        error_message: "向量读取失败",
      },
      total_images: 3,
      vector_images: 1,
      missing_vectors: 2,
      clusters: [],
      singletons: { count: 0, preview_nodes: [] },
    };
    const props = renderClusterView({ result: failedResult, job: failedResult.job, error: "向量读取失败" });

    expect(screen.getByText("聚类分析失败")).toBeTruthy();
    expect(screen.getByText("向量读取失败")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain("向量读取失败");
    expect(screen.queryByText("当前范围没有图像素材")).toBeNull();
    expect(screen.queryByRole("button", { name: /生成缺失向量/ })).toBeNull();
    const retryButtons = screen.getAllByRole("button", { name: /重新分析/ });
    fireEvent.click(retryButtons[retryButtons.length - 1]);
    expect(props.onRefresh).toHaveBeenCalledTimes(1);
  });

  it("explains when the current range has images but no vectors", () => {
    const job = makeClusterJob({
      total_images: 3,
      vector_images: 0,
      missing_vectors: 3,
      clustered_images: 0,
      singleton_images: 0,
      cluster_count: 0,
    });
    const result = {
      ...makeClusterResult(),
      job,
      total_images: 3,
      vector_images: 0,
      missing_vectors: 3,
      clustered_images: 0,
      singleton_images: 0,
      cluster_count: 0,
      clusters: [],
      singletons: { count: 0, preview_nodes: [] },
    };
    const props = renderClusterView({ result, job });

    expect(screen.getByText("当前范围没有可用于聚类的图像向量")).toBeTruthy();
    expect(screen.getByText("本次实际参与 0 / 3 张；补齐向量后可把剩余 3 张纳入下一次分析。")).toBeTruthy();
    expect(screen.getByText("生成缺失向量只会补建索引向量，不会移动、删除或标记素材。")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /生成缺失向量/ })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: /生成缺失向量/ }));
    expect(props.onBackfillMissingVectors).toHaveBeenCalledTimes(1);
  });

  it("offers a loose retry when no similar cluster is found", () => {
    const job = makeClusterJob({
      total_images: 3,
      vector_images: 3,
      missing_vectors: 0,
      clustered_images: 0,
      singleton_images: 3,
      cluster_count: 0,
    });
    const result = {
      ...makeClusterResult(),
      job,
      total_images: 3,
      vector_images: 3,
      missing_vectors: 0,
      clustered_images: 0,
      singleton_images: 3,
      cluster_count: 0,
      clusters: [],
      singletons: { count: 3, preview_nodes: [] },
    };
    const props = renderClusterView({ result, job, tightness: "standard" });

    expect(screen.getByText("没有达到相似阈值的图片组")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "切换到宽松" }));
    expect(props.onTightnessChange).toHaveBeenCalledWith("loose");
  });

  it("offers the map view when no cluster is found but map nodes exist", () => {
    const singleton = makeAsset({ asset_id: "asset-map-singleton", relative_path: "Day1/map-singleton.jpg" });
    const job = makeClusterJob({
      total_images: 1,
      vector_images: 1,
      missing_vectors: 0,
      clustered_images: 0,
      singleton_images: 1,
      cluster_count: 0,
    });
    const result = {
      ...makeClusterResult(),
      job,
      total_images: 1,
      vector_images: 1,
      missing_vectors: 0,
      clustered_images: 0,
      singleton_images: 1,
      cluster_count: 0,
      clusters: [],
      singletons: { count: 1, preview_nodes: [{ asset: singleton, role: "singleton" as const, similarity_to_representative: null }] },
      map_layout: { method: "umap", random_seed: 42, coordinate_space: "unit_cube", point_count: 1 },
      map_nodes: [{ asset_id: singleton.asset_id, cluster_id: null, role: "singleton" as const, asset: singleton, x: 0.5, y: 0.5, z: 0.5, similarity_to_representative: null }],
      map_edges: [],
    };
    renderClusterView({ result, job, tightness: "standard" });

    expect(screen.getByText("没有达到相似阈值的图片组")).toBeTruthy();
    expect(screen.getByText("三维空间仍可查看这些参与图片在相似空间中的位置与深度分布。")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "查看三维空间" }));

    expect(screen.getByRole("region", { name: "三维聚类空间" })).toBeTruthy();
    expect(screen.queryByText("没有达到相似阈值的图片组")).toBeNull();
  });

  it("does not suggest loose retry when already using loose clustering", () => {
    const job = makeClusterJob({
      total_images: 3,
      vector_images: 3,
      missing_vectors: 0,
      clustered_images: 0,
      singleton_images: 3,
      cluster_count: 0,
    });
    const result = {
      ...makeClusterResult(),
      job,
      total_images: 3,
      vector_images: 3,
      missing_vectors: 0,
      clustered_images: 0,
      singleton_images: 3,
      cluster_count: 0,
      clusters: [],
      singletons: { count: 3, preview_nodes: [] },
    };
    renderClusterView({ result, job, tightness: "loose" });

    expect(screen.getByText(/宽松模式下仍没有达到相似阈值/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "切换到宽松" })).toBeNull();
  });
});
