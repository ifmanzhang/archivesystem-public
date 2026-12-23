import { describe, expect, it } from "vitest";
import type { ImageClusterGroup, ImageClusterJob } from "../models";
import {
  activeImageClusterPhaseLabel,
  activeImageClusterProgressText,
  imageClusterAlgorithmLabel,
  imageClusterPreviewFormatDistribution,
  imageClusterPhaseLabel,
  imageClusterPreviewFormats,
  imageClusterPreviewShotRange,
  imageClusterProgressText,
  imageClusterTightnessLabel,
} from "../utils/formatting";
import { makeAsset } from "../../../__tests__/componentTestFactories";

function job(overrides: Partial<ImageClusterJob> = {}): ImageClusterJob {
  return {
    job_id: "job-1",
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
    vector_images: null,
    missing_vectors: null,
    clustered_images: null,
    singleton_images: null,
    cluster_count: null,
    error_message: null,
    progress: {},
    ...overrides,
  };
}

function group(overrides: Partial<ImageClusterGroup> = {}): ImageClusterGroup {
  return {
    cluster_id: "cluster-1",
    group_id: null,
    canonical_group_id: null,
    label: "簇 1",
    size: 4,
    status: null,
    reviewed: null,
    collection_id: null,
    average_similarity: null,
    max_similarity: null,
    representative_asset_id: "asset-a",
    preview_nodes: [
      {
        asset: makeAsset({ asset_id: "asset-a", file_format: "jpg", shot_at: "2025-01-03 10:00:00" }),
        role: "representative",
        similarity_to_representative: null,
      },
      {
        asset: makeAsset({ asset_id: "asset-b", file_format: "arw", shot_at: "2025-01-01 11:00:00" }),
        role: "member",
        similarity_to_representative: null,
      },
      {
        asset: makeAsset({ asset_id: "asset-c", file_format: "jpg", shot_at: "2025-01-03 12:00:00" }),
        role: "member",
        similarity_to_representative: null,
      },
      {
        asset: makeAsset({ asset_id: "asset-d", file_format: "dng", shot_at: "not-a-date" }),
        role: "member",
        similarity_to_representative: null,
      },
    ],
    preview_edges: [],
    edge_count: 0,
    ...overrides,
  };
}

describe("imageClusterFormatting", () => {
  it("formats phase and progress labels from job progress", () => {
    const running = job({ progress: { phase_label: "正在生成预览图谱", processed: 12, total: 40 } });

    expect(imageClusterPhaseLabel(running)).toBe("正在生成预览图谱");
    expect(activeImageClusterPhaseLabel(running)).toBe("正在生成预览图谱");
    expect(imageClusterProgressText(running)).toBe("12 / 40 张");
    expect(activeImageClusterProgressText(running)).toBe("12 / 40 张");
    expect(activeImageClusterProgressText(job({ status: "cancelling", progress: { processed: 8, total: 40 } }))).toBe("8 / 40 张");
  });

  it("uses feature units while reporting weighted similarity progress", () => {
    const running = job({ scan_phase: "clustering_similarity", progress: { processed: 3, total: 8 } });

    expect(imageClusterPhaseLabel(running)).toBe("正在计算加权相似度");
    expect(imageClusterProgressText(running)).toBe("3 / 8 项特征");
  });

  it("hides active labels for completed jobs and falls back to algorithm labels", () => {
    const completed = job({ status: "completed", progress: {}, algorithm_mode: "approx" });

    expect(activeImageClusterPhaseLabel(completed)).toBe("");
    expect(activeImageClusterProgressText(completed)).toBe("");
    expect(imageClusterProgressText(completed)).toBe("近似近邻图聚类");
  });

  it("formats algorithm, tightness, preview formats, and preview dates", () => {
    expect(imageClusterAlgorithmLabel("exact")).toBe("精确层次聚类");
    expect(imageClusterAlgorithmLabel(null)).toBe("自动选择");
    expect(imageClusterTightnessLabel("strict")).toBe("严格");
    expect(imageClusterTightnessLabel("loose")).toBe("宽松");
    expect(imageClusterTightnessLabel(undefined)).toBe("标准");
    expect(imageClusterPreviewFormats(group())).toBe("JPG / ARW / DNG");
    expect(imageClusterPreviewFormatDistribution(group())).toBe("JPG 2 / ARW 1 / DNG 1");
    expect(imageClusterPreviewShotRange(group())).toBe("2025-01-01 至 2025-01-03");
  });
});
