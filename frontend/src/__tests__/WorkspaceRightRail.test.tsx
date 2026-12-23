import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { WorkspaceRightRail } from "../workspace/WorkspaceRightRail";
import type {
  WorkspaceClustersCapability,
  WorkspaceCopyCapability,
  WorkspaceLayoutCapability,
  WorkspaceLibraryCapability,
  WorkspaceNavigationCapability,
  WorkspaceStorageCapability,
} from "../workspace/useWorkspaceController";
import { makeAsset, makeImportPreflightPlan } from "./componentTestFactories";

vi.mock("../features/image-clusters", async () => {
  const { ClusterRightRailSummary } = await import("../features/image-clusters/components/ClusterRightRailSummary");
  return { LazyClusterRightRailSummary: ClusterRightRailSummary };
});

afterEach(() => {
  cleanup();
});

type WorkspaceRightRailTestProps = {
  layout: WorkspaceLayoutCapability;
  navigation: WorkspaceNavigationCapability;
  library: WorkspaceLibraryCapability;
  clusters: WorkspaceClustersCapability;
  storage: WorkspaceStorageCapability;
  copy: WorkspaceCopyCapability;
};

function makeLayoutCapability(overrides: Partial<WorkspaceLayoutCapability> = {}): WorkspaceLayoutCapability {
  return {
    rightRailCollapsed: false,
    setRightRailCollapsed: vi.fn(),
    startRailResize: vi.fn(),
    ...overrides,
  } as WorkspaceLayoutCapability;
}

function makeNavigationCapability(overrides: Partial<WorkspaceNavigationCapability> = {}): WorkspaceNavigationCapability {
  return {
    workspaceModule: "library",
    isMediaWorkspace: false,
    isLibraryWorkspace: false,
    showImportControls: false,
    centerMode: "grid",
    ...overrides,
  } as WorkspaceNavigationCapability;
}

function makeLibraryCapability(overrides: Partial<WorkspaceLibraryCapability> = {}): WorkspaceLibraryCapability {
  return overrides as WorkspaceLibraryCapability;
}

function renderRightRail(props: WorkspaceRightRailTestProps) {
  return render(<WorkspaceRightRail {...props} />);
}

type ClusterControllerOverrides = Partial<WorkspaceClustersCapability> | { clusters: WorkspaceClustersCapability };

function makeClusterController(overrides: ClusterControllerOverrides = {}): WorkspaceRightRailTestProps {
  const representative = makeAsset({ asset_id: "asset-a", relative_path: "Day1/representative.arw", file_format: "arw", shot_at: "2025-01-01 10:00:00" });
  const member = makeAsset({ asset_id: "asset-b", relative_path: "Day1/member.jpg", file_format: "jpg", shot_at: "2025-01-03 11:00:00" });
  const clusterOverrides = "clusters" in overrides ? overrides.clusters : overrides;
  const clusters = {
      clusterBusy: false,
      clusterTightness: "standard",
      clusterSimilarityPreset: "balanced_visual",
      clusterSimilarityWeights: null,
      setClusterSimilarityPreset: vi.fn(),
      setClusterSimilarityWeights: vi.fn(),
      setClusterTightnessAndRestart: vi.fn(),
      startClusterAnalysis: vi.fn(),
      refreshClusterAnalysis: vi.fn(),
      selectedClusterId: "cluster-1",
      clusterJob: null,
      clusterResult: {
        job: {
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
          total_images: 2,
          vector_images: 2,
          missing_vectors: 0,
          clustered_images: 2,
          singleton_images: 0,
          cluster_count: 1,
          error_message: null,
          progress: {},
        },
        run_id: null,
        scope_label: "当前目录 Day1",
        generated_at: "2026-01-01T00:00:00Z",
        tightness: "standard",
        similarity_profile: null,
        feature_availability: [],
        weighted_similarity_summary: null,
        missing_vector_policy: null,
        large_scope_policy: null,
        algorithm_mode: "exact",
        stale: null,
        total_images: 2,
        vector_images: 2,
        missing_vectors: 0,
        clustered_images: 2,
        singleton_images: 0,
        cluster_count: 1,
        warnings: [],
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
            preview_edges: [],
            edge_count: 0,
          },
        ],
        singletons: { count: 0, preview_nodes: [] },
        map_layout: null,
        map_nodes: [],
        map_edges: [],
      },
    ...clusterOverrides,
  } as WorkspaceClustersCapability;
  return {
    layout: makeLayoutCapability(),
    navigation: makeNavigationCapability({
      workspaceModule: "library",
      isMediaWorkspace: true,
      isLibraryWorkspace: true,
      centerMode: "cluster",
    }),
    library: makeLibraryCapability(),
    clusters,
    storage: {} as WorkspaceStorageCapability,
    copy: {} as WorkspaceCopyCapability,
  };
}

describe("WorkspaceRightRail cluster summary", () => {
  it("shows representative and preview formats for the selected cluster", () => {
    const { container } = renderRightRail(makeClusterController());

    expect(container.textContent).toContain("当前簇 · 簇 1");
    expect(container.textContent).toContain("代表图");
    expect(container.textContent).toContain("最接近本簇加权中心");
    expect(container.textContent).toContain("representative.arw");
    expect(container.textContent).toContain("代表图路径");
    expect(container.textContent).toContain("Day1/representative.arw");
    expect(container.querySelector(".cluster-right-representative")).toBeTruthy();
    expect(container.textContent).toContain("预览格式");
    expect(container.textContent).toContain("ARW 1 / JPG 1");
    expect(container.textContent).toContain("相似连接");
    expect(container.textContent).toContain("0 条");
    expect(container.textContent).toContain("预览相似");
    expect(container.textContent).toContain("90% 至 100%");
    expect(container.textContent).toContain("预览日期");
    expect(container.textContent).toContain("2025-01-01 至 2025-01-03");
    expect(container.textContent).toContain("生成时间");
  });

  it("shows partial preview coverage for large selected clusters", () => {
    const base = makeClusterController();
    const clusterResult = base.clusters.clusterResult!;
    const cluster = clusterResult.clusters[0];
    const { container } = renderRightRail(
      makeClusterController({
        ...base.clusters,
        clusterResult: {
          ...clusterResult,
          clusters: [{ ...cluster, size: 12 }],
        },
      }),
    );

    expect(container.textContent).toContain("摘要预览");
    expect(container.textContent).toContain("2 / 12 张");
    expect(container.textContent).toContain("右侧只显示预览摘要，不是完整成员列表；完整成员请在中间栏展开此簇查看。");
    expect(container.querySelector(".cluster-right-preview-note")).toBeTruthy();
  });

  it("explains selected clusters that have no preview nodes", () => {
    const base = makeClusterController();
    const clusterResult = base.clusters.clusterResult!;
    const cluster = clusterResult.clusters[0];
    const { container } = renderRightRail(
      makeClusterController({
        ...base.clusters,
        clusterResult: {
          ...clusterResult,
          clusters: [{ ...cluster, preview_nodes: [] }],
        },
      }),
    );

    expect(container.textContent).toContain("当前簇没有可展示的预览节点");
    expect(container.textContent).toContain("完整成员请在中间栏展开此簇查看");
    expect(container.querySelector(".cluster-right-representative")).toBeFalsy();
  });

  it("does not treat the first cluster as selected by default", () => {
    const { container } = renderRightRail(
      makeClusterController({
        ...makeClusterController().clusters,
        selectedClusterId: null,
      }),
    );

    expect(container.textContent).toContain("当前簇");
    expect(container.textContent).toContain("在分组图谱或三维空间中选择一个簇后");
    expect(container.textContent).not.toContain("representative.arw");
    expect(container.querySelector(".cluster-right-representative")).toBeFalsy();
  });

  it("shows image cluster warnings in the right rail", () => {
    const base = makeClusterController();
    const clusterResult = base.clusters.clusterResult!;
    const { container } = render(
      <WorkspaceRightRail
        {...makeClusterController({
          clusters: {
            ...base.clusters,
            clusterResult: {
              ...clusterResult,
              warnings: [
                "有 1 张图片的向量维度与当前模型不一致，已跳过。",
                "有 1 张图片有向量记录，但 Qdrant 向量点不可读取，已按缺向量跳过。",
              ],
            },
          },
        })}
      />,
    );

    expect(screen.getAllByText("聚类提示 · 2 条")).toHaveLength(1);
    expect(container.textContent).toContain("有 1 张图片的向量维度与当前模型不一致，已跳过。");
    expect(container.textContent).toContain("有 1 张图片有向量记录，但 Qdrant 向量点不可读取，已按缺向量跳过。");
  });

  it("shows stale image cluster results in the right rail", () => {
    const base = makeClusterController();
    const clusterResult = base.clusters.clusterResult!;
    const { container } = render(
      <WorkspaceRightRail
        {...makeClusterController({
          clusters: {
            ...base.clusters,
            clusterResult: {
              ...clusterResult,
              stale: true,
            },
          },
        })}
      />,
    );

    expect(container.textContent).toContain("结果可能已过期");
    expect(container.textContent).toContain("这个临时结果已超过 24 小时");
    expect(container.textContent).toContain("过期结果生成时间");
    expect(container.textContent).toContain("重新分析只会重新计算图谱，不会移动、删除或标记任何素材。");
  });

  it("explains missing vector participation in the right rail", () => {
    const base = makeClusterController();
    const clusterResult = base.clusters.clusterResult!;
    const { container } = render(
      <WorkspaceRightRail
        {...makeClusterController({
          clusters: {
            ...base.clusters,
            clusterResult: {
              ...clusterResult,
              total_images: 10,
              vector_images: 7,
              missing_vectors: 3,
            },
          },
        })}
      />,
    );

    expect(container.textContent).toContain("本次实际参与 7 / 10 张");
    expect(container.textContent).toContain("补齐向量后可把剩余 3 张纳入下一次分析");
    expect(container.textContent).toContain("这 3 张没有进入当前相似簇和三维空间");
    expect(container.textContent).toContain("请在中间栏生成缺失向量后重新分析");
    expect(container.textContent).toContain("生成缺失向量只会补建索引向量，不会移动、删除或标记素材。");
  });

  it("shows active image cluster progress in the right rail", () => {
    const base = makeClusterController();
    const { container } = render(
      <WorkspaceRightRail
        {...makeClusterController({
          clusters: {
            ...base.clusters,
            selectedClusterId: null,
            clusterResult: null,
            clusterJob: {
              job_id: "cluster-job-running",
              root_id: "root-1",
              status: "running",
              scan_phase: "vector_loading",
              run_id: null,
              tightness: "standard",
              similarity_profile: null,
              algorithm_mode: "exact",
              result_ready: false,
              result_path: null,
              total_images: 40,
              vector_images: 0,
              missing_vectors: 0,
              clustered_images: 0,
              singleton_images: 0,
              cluster_count: 0,
              error_message: null,
              progress: { phase_label: "正在读取图像向量", processed: 12, total: 40 },
            },
          },
        })}
      />,
    );

    expect(container.textContent).toContain("正在分析");
    expect(container.textContent).toContain("阶段");
    expect(container.textContent).toContain("正在读取图像向量");
    expect(container.textContent).toContain("进度");
    expect(container.textContent).toContain("12 / 40 张");
    expect(container.textContent).toContain("相似簇计算中");
    expect(container.textContent).toContain("未成簇计算中");
    expect(screen.getByRole("status").textContent).toContain("正在分析");
  });

  it("ignores old cluster result details while a new cluster job is running", () => {
    const base = makeClusterController();
    const { container } = render(
      <WorkspaceRightRail
        {...makeClusterController({
          clusters: {
            ...base.clusters,
            clusterSimilarityPreset: "near_duplicate",
            clusterBusy: true,
            selectedClusterId: "cluster-1",
            clusterResult: {
              ...base.clusters.clusterResult!,
              feature_availability: [
                { feature_id: "dinov2", label: "DINOv2", available: false, reason: null, available_images: 0, missing_images: 2 },
              ],
              similarity_profile: {
                preset: "balanced_visual",
                preset_label: "视觉综合",
                weight_source: "preset",
                active_features: ["openclip"],
                weights: {
                  openclip: 35,
                  dinov2: 25,
                  color: 10,
                  near_duplicate_hash: 5,
                  composition_edges: 10,
                  crop_local: 10,
                  texture: 3,
                  exif_time_device: 2,
                },
              },
            },
            clusterJob: {
              job_id: "cluster-job-running",
              root_id: "root-1",
              status: "running",
              scan_phase: "vector_loading",
              run_id: null,
              tightness: "standard",
              similarity_profile: null,
              algorithm_mode: "exact",
              result_ready: false,
              result_path: null,
              total_images: 40,
              vector_images: 0,
              missing_vectors: 0,
              clustered_images: 0,
              singleton_images: 0,
              cluster_count: 0,
              error_message: null,
              progress: { phase_label: "正在读取图像向量", processed: 12, total: 40 },
            },
          },
        })}
      />,
    );

    expect(container.textContent).toContain("正在分析");
    expect(container.textContent).toContain("正在读取图像向量");
    expect(container.textContent).not.toContain("representative.arw");
    expect(container.textContent).not.toContain("生成时间");
    expect(container.textContent).not.toContain("设置已变更");
    expect(container.querySelector(".cluster-feature-availability")).toBeFalsy();
    expect(container.querySelector(".cluster-right-representative")).toBeFalsy();
  });

  it("labels cancelling image cluster jobs clearly", () => {
    const base = makeClusterController();
    render(
      <WorkspaceRightRail
        {...makeClusterController({
          clusters: {
            ...base.clusters,
            clusterResult: null,
            clusterJob: {
              job_id: "cluster-job-cancelling",
              root_id: "root-1",
              status: "cancelling",
              scan_phase: "vector_loading",
              run_id: null,
              tightness: "standard",
              similarity_profile: null,
              algorithm_mode: "exact",
              result_ready: false,
              result_path: null,
              total_images: 40,
              vector_images: 0,
              missing_vectors: 0,
              clustered_images: 0,
              singleton_images: 0,
              cluster_count: 0,
              error_message: null,
              progress: { processed: 8, total: 40 },
            },
          },
        })}
      />,
    );

    expect(screen.getByText("正在取消")).toBeTruthy();
    expect(screen.getByText("8 / 40 张")).toBeTruthy();
  });

  it("shows image cluster failure details in the right rail", () => {
    const base = makeClusterController();
    render(
      <WorkspaceRightRail
        {...makeClusterController({
          clusters: {
            ...base.clusters,
            selectedClusterId: null,
            clusterResult: null,
            clusterJob: {
              job_id: "cluster-job-failed",
              root_id: "root-1",
              status: "failed",
              scan_phase: "failed",
              run_id: null,
              tightness: "standard",
              similarity_profile: null,
              algorithm_mode: "exact",
              result_ready: false,
              result_path: null,
              total_images: 0,
              vector_images: 0,
              missing_vectors: 0,
              clustered_images: 0,
              singleton_images: 0,
              cluster_count: 0,
              error_message: "当前范围没有可读取的向量",
              progress: {},
            },
          },
        })}
      />,
    );

    expect(screen.getByText("分析失败")).toBeTruthy();
    expect(screen.getByText("错误")).toBeTruthy();
    expect(screen.getByText("当前范围没有可读取的向量")).toBeTruthy();
  });

  it("uses the cluster result tightness in the right rail summary", () => {
    const base = makeClusterController();
    const clusterResult = base.clusters.clusterResult!;
    const { container } = render(
      <WorkspaceRightRail
        {...makeClusterController({
          clusters: {
            ...base.clusters,
            clusterTightness: "strict",
            clusterResult: {
              ...clusterResult,
              tightness: "loose",
              job: { ...clusterResult.job, tightness: "loose" },
            },
          },
        })}
      />,
    );

    expect(container.textContent).toContain("松紧");
    expect(container.textContent).toContain("宽松");
  });

  it("shows similarity settings and lets the user change preset and weights", () => {
    const setClusterSimilarityPreset = vi.fn();
    const setClusterSimilarityWeights = vi.fn();
    const refreshClusterAnalysis = vi.fn();
    const base = makeClusterController();
    const { container } = render(
      <WorkspaceRightRail
        {...makeClusterController({
          clusters: {
            ...base.clusters,
            setClusterSimilarityPreset,
            setClusterSimilarityWeights,
            refreshClusterAnalysis,
          },
        })}
      />,
    );

    expect(screen.getByText("相似度设置")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("预设"), { target: { value: "near_duplicate" } });
    expect(setClusterSimilarityPreset).toHaveBeenCalledWith("near_duplicate");

    fireEvent.click(screen.getByText("高级权重"));
    const openclipInput = screen.getByLabelText("OpenCLIP") as HTMLInputElement;
    fireEvent.change(openclipInput, { target: { value: "42" } });
    expect(setClusterSimilarityWeights).toHaveBeenCalledWith(expect.objectContaining({ openclip: 42 }));

    fireEvent.click(screen.getByRole("button", { name: "按当前设置重新分析" }));
    expect(refreshClusterAnalysis).toHaveBeenCalledWith("standard");
    expect(container.textContent).not.toContain("raw vector");
  });

  it("marks cluster results as stale against changed similarity settings", () => {
    const base = makeClusterController();
    const clusterResult = base.clusters.clusterResult!;
    render(
      <WorkspaceRightRail
        {...makeClusterController({
          clusters: {
            ...base.clusters,
            clusterSimilarityPreset: "near_duplicate",
            clusterResult: {
              ...clusterResult,
              similarity_profile: {
                preset: "balanced_visual",
                preset_label: "视觉综合",
                weight_source: "preset",
                active_features: ["openclip"],
                weights: {
                  openclip: 35,
                  dinov2: 25,
                  color: 10,
                  near_duplicate_hash: 5,
                  composition_edges: 10,
                  crop_local: 10,
                  texture: 3,
                  exif_time_device: 2,
                },
              },
            },
          },
        })}
      />,
    );

    expect(screen.getByText("设置已变更")).toBeTruthy();
    expect(screen.getByText("当前图谱仍是旧设置的结果；点击下方按钮才会按新设置重新分析。")).toBeTruthy();
  });

  it("locks similarity setting controls while a cluster job is running", () => {
    const base = makeClusterController();
    render(
      <WorkspaceRightRail
        {...makeClusterController({
          clusters: {
            ...base.clusters,
            clusterBusy: true,
          },
        })}
      />,
    );

    expect((screen.getByLabelText("预设") as HTMLSelectElement).disabled).toBe(true);
    expect((screen.getByLabelText("松紧") as HTMLSelectElement).disabled).toBe(true);
    fireEvent.click(screen.getByText("高级权重"));
    expect((screen.getByLabelText("OpenCLIP") as HTMLInputElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "恢复此预设" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "按当前设置重新分析" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("shows all similarity feature availability rows in the right rail", () => {
    const base = makeClusterController();
    const clusterResult = base.clusters.clusterResult!;
    const { container } = render(
      <WorkspaceRightRail
        {...makeClusterController({
          clusters: {
            ...base.clusters,
            clusterResult: {
              ...clusterResult,
              feature_availability: [
                { feature_id: "openclip", label: "OpenCLIP", available: true, reason: null, available_images: 2, missing_images: 0 },
                { feature_id: "dinov2", label: "DINOv2", available: false, reason: null, available_images: 0, missing_images: 2 },
                { feature_id: "color", label: "颜色", available: true, reason: null, available_images: 2, missing_images: 0 },
                { feature_id: "near_duplicate_hash", label: "近重复哈希", available: true, reason: null, available_images: 2, missing_images: 0 },
                { feature_id: "composition_edges", label: "构图/边缘", available: true, reason: null, available_images: 2, missing_images: 0 },
                { feature_id: "crop_local", label: "裁切局部匹配", available: true, reason: null, available_images: 2, missing_images: 0 },
                { feature_id: "texture", label: "纹理", available: true, reason: null, available_images: 2, missing_images: 0 },
                { feature_id: "exif_time_device", label: "EXIF 时间/设备", available: true, reason: null, available_images: 1, missing_images: 1 },
              ],
              weighted_similarity_summary: {
                active_weight_total: 75,
                note: null,
                normalized_weights: {
                  openclip: 0.46,
                  color: 0.13,
                  crop_local: 0.13,
                  dinov2: 0,
                },
              },
            },
          },
        })}
      />,
    );

    expect(container.querySelectorAll(".cluster-feature-availability > div")).toHaveLength(8);
    expect(screen.getByText("裁切局部匹配")).toBeTruthy();
    expect(screen.getByText("EXIF 时间/设备")).toBeTruthy();
    expect(screen.getByText("缺失 2")).toBeTruthy();
    expect(screen.getByText("可用 1 / 缺 1")).toBeTruthy();
    expect(screen.getByText("参与加权")).toBeTruthy();
    expect(screen.getByText("3 项特征")).toBeTruthy();
  });
});

describe("WorkspaceRightRail import preflight", () => {
  it("shows import preflight confirmation instead of the media inspector", () => {
    const executeImportPlan = vi.fn();
    renderRightRail({
      layout: makeLayoutCapability(),
      navigation: makeNavigationCapability({
        workspaceModule: "import",
        importSurface: "image",
        isMediaWorkspace: true,
        showImportControls: true,
      }),
      library: makeLibraryCapability({
        importPlan: makeImportPreflightPlan(),
        updateChangedFiles: null,
        importExecuting: false,
        executeImportPlan,
      }),
      clusters: {} as WorkspaceClustersCapability,
      storage: {} as WorkspaceStorageCapability,
      copy: {} as WorkspaceCopyCapability,
    });

    expect(screen.getByText("导入计划")).toBeTruthy();
    expect(screen.getByText("请先在中间区域选择是否更新变化文件。")).toBeTruthy();
    expect((screen.getByRole("button", { name: /只导入新增/ }) as HTMLButtonElement).disabled).toBe(true);
  });
});
