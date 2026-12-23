import { beforeEach, describe, expect, it, vi } from "vitest";
import { imageClustersApi } from "../api";
import type {
  WireImageClusterBulkAction,
  WireImageClusterDecisionResponse,
  WireImageClusterExplanation,
  WireImageClusterGroup,
  WireImageClusterGroupPage,
  WireImageClusterJob,
  WireImageClusterRefreshResponse,
  WireImageClusterResult,
  WireImageClusterRun,
  WireImageClusterRunGroups,
} from "../wire";

const requestMock = vi.hoisted(() => vi.fn());

vi.mock("../../../api/client", () => ({
  queryString: (params: Record<string, unknown>) => {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (Array.isArray(value)) {
        if (value.length) query.set(key, value.join(","));
      } else if (value) {
        query.set(key, String(value));
      }
    }
    const serialized = query.toString();
    return serialized ? `?${serialized}` : "";
  },
  request: requestMock,
}));

const wireJob: WireImageClusterJob = {
  job_id: "job-1",
  root_id: "root-1",
  status: "queued",
  scan_phase: "queued",
  tightness: "standard",
  result_ready: false,
  algorithm_mode: "future-mode",
};

const wireGroup: WireImageClusterGroup = {
  cluster_id: "cluster-1",
  label: "Cluster 1",
  size: 0,
  preview_nodes: [],
  preview_edges: [],
  edge_count: 0,
};

const wireGroupPage: WireImageClusterGroupPage = {
  job_id: "job-1",
  cluster_id: "cluster-1",
  page: 2,
  page_size: 40,
  total: 0,
  nodes: [],
  edges: [],
};

const wireRun: WireImageClusterRun = {
  run_id: "run-1",
  root_id: "root-1",
  scope_hash: "scope-hash",
  scope_label: "All images",
  settings_hash: "settings-hash",
  model_id: "model-1",
  qdrant_collection: "collection-1",
  tightness: "future-tightness",
  similarity_preset: "future-preset",
  status: "ready",
  generated_at: "2026-07-10T12:00:00Z",
};

const wireRunGroups: WireImageClusterRunGroups = {
  run: wireRun,
  page: 1,
  page_size: 25,
  total: 0,
  items: [],
};

const wireResult: WireImageClusterResult = {
  job: wireJob,
  tightness: "standard",
  total_images: 0,
  vector_images: 0,
  missing_vectors: 0,
  clustered_images: 0,
  singleton_images: 0,
  cluster_count: 0,
  clusters: [],
  singletons: { count: 0, preview_nodes: [] },
};

const wireDecision: WireImageClusterDecisionResponse = {
  run_id: "run-1",
  decision: "ignore",
};

const wireBulkAction: WireImageClusterBulkAction = {
  run_id: "run-1",
  action: "update",
  status: "completed",
  updated_count: 1,
  added_count: 0,
  skipped_count: 0,
};

const wireExplanation: WireImageClusterExplanation = {
  run_id: "run-1",
  group_id: "grp-1",
  summary: "No explanation features available.",
};

const wireRefresh: WireImageClusterRefreshResponse = {
  run_id: "run-1",
  mode: "incremental",
  requires_full_rerun: false,
  message: "Refreshed",
};

function parsedRequestBody(callIndex: number): unknown {
  const options = requestMock.mock.calls[callIndex]?.[1] as RequestInit;
  return JSON.parse(String(options.body));
}

describe("imageClustersApi", () => {
  beforeEach(() => {
    requestMock.mockReset();
  });

  it("serializes create payloads through the wire adapter and adapts job defaults", async () => {
    requestMock.mockResolvedValue(wireJob);

    const job = await imageClustersApi.createJob({
      root_id: "root-1",
      folder_path: null,
      media_types: ["image"],
    });

    expect(requestMock).toHaveBeenCalledWith("/api/image-clusters/jobs", {
      method: "POST",
      body: expect.any(String),
    });
    expect(parsedRequestBody(0)).toEqual({
      root_id: "root-1",
      folder_path: null,
      media_types: ["image"],
      tightness: "standard",
      similarity_preset: "balanced_visual",
      missing_vector_policy: "skip",
      large_scope_policy: "degraded",
    });
    expect(job).toMatchObject({
      run_id: null,
      tightness: "standard",
      similarity_profile: null,
      algorithm_mode: null,
      progress: null,
      total_images: null,
    });
  });

  it("adapts a job result wire response into stable UI defaults", async () => {
    requestMock.mockResolvedValue(wireResult);

    const result = await imageClustersApi.getJob("job-1");

    expect(requestMock).toHaveBeenCalledWith("/api/image-clusters/jobs/job-1");
    expect(result).toMatchObject({
      run_id: null,
      feature_availability: [],
      warnings: [],
      map_nodes: [],
      map_edges: [],
      clusters: [],
      algorithm_mode: null,
    });
    expect(result.job.algorithm_mode).toBeNull();
  });

  it("builds group and singleton page URLs and adapts their responses", async () => {
    requestMock
      .mockResolvedValueOnce(wireGroupPage)
      .mockResolvedValueOnce({ ...wireGroupPage, cluster_id: "singletons", page: 3, page_size: 25 });

    const group = await imageClustersApi.getGroup("job-1", "cluster-1", 2, 40);
    const singletons = await imageClustersApi.getSingletons("job-1", 3, 25);

    expect(requestMock).toHaveBeenNthCalledWith(
      1,
      "/api/image-clusters/jobs/job-1/clusters/cluster-1?page=2&page_size=40",
    );
    expect(requestMock).toHaveBeenNthCalledWith(
      2,
      "/api/image-clusters/jobs/job-1/singletons?page=3&page_size=25",
    );
    expect(group).toMatchObject({ nodes: [], edges: [] });
    expect(singletons).toMatchObject({ cluster_id: "singletons", nodes: [], edges: [] });
  });

  it("adapts persisted run reads, preserving unknown open enum values", async () => {
    requestMock
      .mockResolvedValueOnce(wireRun)
      .mockResolvedValueOnce(wireRunGroups)
      .mockResolvedValueOnce(wireGroup)
      .mockResolvedValueOnce(wireExplanation);

    const run = await imageClustersApi.getRun("run-1");
    const groups = await imageClustersApi.listRunGroups("run-1", { status: "pending", page: 2, page_size: 25 });
    const group = await imageClustersApi.getGroupDetail("run-1", "grp-1");
    const explanation = await imageClustersApi.getGroupExplanation("run-1", "grp-1");

    expect(requestMock).toHaveBeenNthCalledWith(1, "/api/image-clusters/runs/run-1");
    expect(requestMock).toHaveBeenNthCalledWith(
      2,
      "/api/image-clusters/runs/run-1/groups?status=pending&page=2&page_size=25",
    );
    expect(requestMock).toHaveBeenNthCalledWith(3, "/api/image-clusters/runs/run-1/groups/grp-1");
    expect(requestMock).toHaveBeenNthCalledWith(4, "/api/image-clusters/runs/run-1/groups/grp-1/explanation");
    expect(run).toMatchObject({
      tightness: "future-tightness",
      similarity_preset: "future-preset",
      similarity_weights: {},
      summary: {},
      warnings: [],
      status_counts: {},
    });
    expect(groups.run.summary).toEqual({});
    expect(group).toMatchObject({ status: null, reviewed: null, preview_nodes: [], preview_edges: [] });
    expect(explanation).toMatchObject({ representative_asset_id: null, edges: [], warnings: [] });
  });

  it("keeps persisted action URLs and request bodies while adapting response defaults", async () => {
    requestMock
      .mockResolvedValueOnce(wireDecision)
      .mockResolvedValueOnce(wireBulkAction)
      .mockResolvedValueOnce(wireBulkAction)
      .mockResolvedValueOnce(wireBulkAction)
      .mockResolvedValueOnce(wireRefresh);

    const decision = await imageClustersApi.setGroupDecision("run-1", "grp-1", "ignore", {});
    const bulk = await imageClustersApi.bulkGroupDecisions("run-1", ["grp-1", "grp-2"], "review", { source: "ui" });
    const saved = await imageClustersApi.saveGroupCollection("run-1", "grp-1", {
      mode: "create",
      collection_name: "Saved",
    });
    const tagged = await imageClustersApi.tagGroup("run-1", "grp-1", { mode: "append", tags: ["review"] });
    const refreshed = await imageClustersApi.refreshRun("run-1");

    expect(requestMock).toHaveBeenNthCalledWith(1, "/api/image-clusters/runs/run-1/groups/grp-1/decisions", {
      method: "POST",
      body: expect.any(String),
    });
    expect(requestMock).toHaveBeenNthCalledWith(2, "/api/image-clusters/runs/run-1/groups/bulk-decisions", {
      method: "POST",
      body: expect.any(String),
    });
    expect(requestMock).toHaveBeenNthCalledWith(3, "/api/image-clusters/runs/run-1/groups/grp-1/save-collection", {
      method: "POST",
      body: expect.any(String),
    });
    expect(requestMock).toHaveBeenNthCalledWith(4, "/api/image-clusters/runs/run-1/groups/grp-1/tags", {
      method: "POST",
      body: expect.any(String),
    });
    expect(requestMock).toHaveBeenNthCalledWith(5, "/api/image-clusters/runs/run-1/refresh", {
      method: "POST",
      body: expect.any(String),
    });
    expect(parsedRequestBody(0)).toEqual({ decision: "ignore", payload: {} });
    expect(parsedRequestBody(1)).toEqual({ group_ids: ["grp-1", "grp-2"], decision: "review", payload: { source: "ui" } });
    expect(parsedRequestBody(2)).toEqual({ mode: "create", collection_name: "Saved" });
    expect(parsedRequestBody(3)).toEqual({ mode: "append", tags: ["review"] });
    expect(parsedRequestBody(4)).toEqual({ mode: "incremental" });
    expect(decision).toMatchObject({ decision_id: null, group_id: null, group: null, target_type: null, target_key: null });
    expect(bulk).toMatchObject({ batch_id: null, failed: [], result: {} });
    expect(saved.failed).toEqual([]);
    expect(tagged.result).toEqual({});
    expect(refreshed).toEqual({
      run_id: "run-1",
      mode: "incremental",
      requires_full_rerun: false,
      message: "Refreshed",
    });
  });
});
