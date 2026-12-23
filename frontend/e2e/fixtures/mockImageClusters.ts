import type { Route } from "@playwright/test";
import type { components } from "../../src/api/generated/openapi";
import { allAssets } from "./mockAssets";
import type { MockState } from "./mockState";

type AssetWire = components["schemas"]["AssetResponse"];
type ImageClusterJobWire = components["schemas"]["ImageClusterJobResponse"];
type ImageClusterResultWire = components["schemas"]["ImageClusterResultResponse"];
type ImageClusterGroupPageWire = components["schemas"]["ImageClusterGroupPageResponse"];
type JsonResponder = (body: unknown, statusCode?: number) => Promise<void>;

export const mockImageClusterJobId = "image_cluster_job_1";
export const mockImageClusterRunId = "image_cluster_run_1";
export const mockImageClusterId = "image_cluster_group_1";
const mockImageClusterResultPath = "mock/image-clusters/image_cluster_job_1.json";

const imageA = {
  ...allAssets[0],
  embedding_model_id: "mock_openclip",
  embedding_status: "indexed",
} satisfies AssetWire;

const imageB = {
  ...allAssets[1],
  embedding_model_id: "mock_openclip",
  embedding_status: "indexed",
} satisfies AssetWire;

const imageC = {
  ...allAssets[2],
  embedding_model_id: null,
  embedding_status: "missing",
} satisfies AssetWire;

const video = { ...allAssets[3] } satisfies AssetWire;
const imageClusterAssets: AssetWire[] = [imageA, imageB, imageC, video];

export const mockImageClusterJob = {
  job_id: mockImageClusterJobId,
  root_id: "root_1",
  status: "completed",
  scan_phase: "result_ready",
  run_id: mockImageClusterRunId,
  tightness: "standard",
  algorithm_mode: "exact",
  result_ready: true,
  result_path: mockImageClusterResultPath,
  total_images: 3,
  vector_images: 2,
  missing_vectors: 1,
  clustered_images: 2,
  singleton_images: 0,
  cluster_count: 1,
  error_message: null,
  progress: {
    phase: "result_ready",
    phase_label: "聚类图谱已生成",
    result_path: mockImageClusterResultPath,
    run_id: mockImageClusterRunId,
    total_images: 3,
    vector_images: 2,
    missing_vectors: 1,
    clustered_images: 2,
    singleton_images: 0,
    cluster_count: 1,
  },
} satisfies ImageClusterJobWire;

const previewNodes = [
  { asset: imageA, role: "representative", similarity_to_representative: 1 },
  { asset: imageB, role: "member", similarity_to_representative: 0.94 },
] as const;

const previewEdges = [
  { source_asset_id: imageA.asset_id, target_asset_id: imageB.asset_id, similarity: 0.94 },
] as const;

export const mockImageClusterResult = {
  job: mockImageClusterJob,
  run_id: mockImageClusterRunId,
  generated_at: "2026-07-10T10:00:00Z",
  scope_label: "Mock Library / 全部图片",
  scope_hash: "mock-scope-hash",
  model_id: "mock_openclip",
  qdrant_collection: "mock_image_vectors",
  tightness: "standard",
  missing_vector_policy: "skip",
  large_scope_policy: "degraded",
  algorithm_mode: "exact",
  stale: false,
  total_images: 3,
  vector_images: 2,
  missing_vectors: 1,
  clustered_images: 2,
  singleton_images: 0,
  cluster_count: 1,
  warnings: [],
  feature_availability: [
    {
      feature_id: "openclip",
      label: "OpenCLIP",
      available: true,
      available_images: 2,
      missing_images: 1,
      reason: "1 张图片缺少 OpenCLIP 向量，已跳过。",
    },
  ],
  weighted_similarity_summary: {
    active_weight_total: 1,
    normalized_weights: { openclip: 1 },
    note: "Mock E2E result",
  },
  map_layout: {
    method: "pca",
    random_seed: 7,
    coordinate_space: "unit_cube",
    point_count: 2,
  },
  map_nodes: [
    {
      asset_id: imageA.asset_id,
      cluster_id: mockImageClusterId,
      role: "representative",
      asset: imageA,
      x: 0.26,
      y: 0.32,
      z: 0.68,
      similarity_to_representative: 1,
    },
    {
      asset_id: imageB.asset_id,
      cluster_id: mockImageClusterId,
      role: "member",
      asset: imageB,
      x: 0.39,
      y: 0.42,
      z: 0.57,
      similarity_to_representative: 0.94,
    },
  ],
  map_edges: [
    {
      cluster_id: mockImageClusterId,
      source_asset_id: imageA.asset_id,
      target_asset_id: imageB.asset_id,
      similarity: 0.94,
    },
  ],
  clusters: [
    {
      cluster_id: mockImageClusterId,
      group_id: mockImageClusterId,
      canonical_group_id: "canonical_mock_group_1",
      label: "海边连拍",
      status: "active",
      reviewed: false,
      collection_id: null,
      size: 2,
      average_similarity: 0.94,
      max_similarity: 0.94,
      representative_asset_id: imageA.asset_id,
      preview_nodes: [...previewNodes],
      preview_edges: [...previewEdges],
      edge_count: 1,
    },
  ],
  singletons: {
    count: 0,
    preview_nodes: [],
  },
} satisfies ImageClusterResultWire;

export function mockImageClusterGroupPage(page = 1, pageSize = 80): ImageClusterGroupPageWire {
  return {
    job_id: mockImageClusterJobId,
    cluster_id: mockImageClusterId,
    page,
    page_size: pageSize,
    total: 2,
    nodes: [...previewNodes],
    edges: [...previewEdges],
  };
}

export function mockImageClusterSingletonPage(page = 1, pageSize = 80): ImageClusterGroupPageWire {
  return {
    job_id: mockImageClusterJobId,
    cluster_id: "singletons",
    page,
    page_size: pageSize,
    total: 0,
    nodes: [],
    edges: [],
  };
}

export async function routeImageClusterApi(
  route: Route,
  state: MockState,
  url: URL,
  json: JsonResponder,
): Promise<boolean> {
  if (!state.withImageClusters) return false;

  const request = route.request();
  if (url.pathname === "/api/assets" && request.method() === "GET") {
    state.assetUrls.push(url.toString());
    const folder = url.searchParams.get("folder_path") || "";
    const items = imageClusterAssets.filter((item) => !folder || item.relative_path.startsWith(`${folder}/`));
    await json({ items, total: items.length, page: 1, page_size: 120, next_cursor: null });
    return true;
  }

  if (url.pathname === "/api/image-clusters/jobs" && request.method() === "POST") {
    state.imageClusterCreateCalls += 1;
    try {
      state.lastImageClusterPayload = request.postDataJSON() as Record<string, unknown>;
    } catch {
      state.lastImageClusterPayload = {};
    }
    await json(mockImageClusterJob);
    return true;
  }

  if (url.pathname === `/api/image-clusters/jobs/${mockImageClusterJobId}` && request.method() === "GET") {
    state.imageClusterGetCalls += 1;
    await json(mockImageClusterResult);
    return true;
  }

  const clusterMatch = url.pathname.match(/^\/api\/image-clusters\/jobs\/([^/]+)\/clusters\/([^/]+)$/);
  if (clusterMatch && request.method() === "GET") {
    state.imageClusterGroupCalls += 1;
    const page = positiveInteger(url.searchParams.get("page"), 1);
    const pageSize = positiveInteger(url.searchParams.get("page_size"), 80);
    await json({
      ...mockImageClusterGroupPage(page, pageSize),
      job_id: decodeURIComponent(clusterMatch[1]),
      cluster_id: decodeURIComponent(clusterMatch[2]),
    });
    return true;
  }

  const singletonMatch = url.pathname.match(/^\/api\/image-clusters\/jobs\/([^/]+)\/singletons$/);
  if (singletonMatch && request.method() === "GET") {
    state.imageClusterSingletonCalls += 1;
    const page = positiveInteger(url.searchParams.get("page"), 1);
    const pageSize = positiveInteger(url.searchParams.get("page_size"), 80);
    await json({
      ...mockImageClusterSingletonPage(page, pageSize),
      job_id: decodeURIComponent(singletonMatch[1]),
    });
    return true;
  }

  return false;
}

function positiveInteger(value: string | null, fallback: number) {
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : fallback;
}
