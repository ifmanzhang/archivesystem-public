import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useImageClusters } from "../hooks/useImageClusters";
import type { ImageClusterJob, ImageClusterResult } from "../models";
import { makeAsset } from "../../../__tests__/componentTestFactories";

const apiMocks = vi.hoisted(() => ({
  createJob: vi.fn(),
  getJob: vi.fn(),
  getGroup: vi.fn(),
  getSingletons: vi.fn(),
  backfillEmbeddings: vi.fn(),
}));

vi.mock("../api", () => ({
  imageClustersApi: {
    createJob: apiMocks.createJob,
    getJob: apiMocks.getJob,
    getGroup: apiMocks.getGroup,
    getSingletons: apiMocks.getSingletons,
  },
}));

vi.mock("../../jobs/api", () => ({
  jobsApi: {
    backfillEmbeddings: apiMocks.backfillEmbeddings,
  },
}));

function deferred<T>() {
  let resolve!: (value: T | PromiseLike<T>) => void;
  const promise = new Promise<T>((resolvePromise) => {
    resolve = resolvePromise;
  });
  return { promise, resolve };
}

function clusterJob(overrides: Partial<ImageClusterJob> = {}): ImageClusterJob {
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
    total_images: 2,
    vector_images: 2,
    missing_vectors: 0,
    clustered_images: 2,
    singleton_images: 0,
    cluster_count: 1,
    error_message: null,
    progress: {},
    ...overrides,
  };
}

function clusterResult(job: ImageClusterJob = clusterJob()): ImageClusterResult {
  const asset = makeAsset();
  return {
    job,
    run_id: null,
    generated_at: "2026-01-01T00:00:00Z",
    scope_label: "当前搜索结果 2 项",
    scope_hash: "hash",
    model_id: "model",
    qdrant_collection: "collection",
    tightness: job.tightness,
    similarity_profile: null,
    feature_availability: [],
    weighted_similarity_summary: null,
    missing_vector_policy: null,
    large_scope_policy: null,
    algorithm_mode: "exact",
    stale: null,
    total_images: job.total_images ?? 0,
    vector_images: job.vector_images ?? 0,
    missing_vectors: job.missing_vectors ?? 0,
    clustered_images: job.clustered_images ?? 0,
    singleton_images: job.singleton_images ?? 0,
    cluster_count: job.cluster_count ?? 0,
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
        representative_asset_id: asset.asset_id,
        average_similarity: 0.93,
        max_similarity: 0.97,
        preview_nodes: [{ asset, role: "representative", similarity_to_representative: 1 }],
        preview_edges: [],
        edge_count: 0,
      },
    ],
    singletons: { count: 0, preview_nodes: [] },
    warnings: [],
    map_layout: null,
    map_nodes: [],
    map_edges: [],
  };
}

function renderClusterHook(options: Partial<Parameters<typeof useImageClusters>[0]> = {}) {
  const setCenterMode = vi.fn();
  const setError = vi.fn();
  const triggerJobRefresh = vi.fn();
  const assetQueryParams = vi.fn(() => ({
    root_id: "root-1",
    folder_path: "Day1",
    media_types: ["image"],
    camera_model_include: ["Sony"],
    page: 1,
    page_size: 120,
    sort_by: "filename",
    sort_dir: "asc",
  }));
  const result = renderHook(() =>
    useImageClusters({
      isLibraryWorkspace: true,
      selectedRootId: "root-1",
      selectedFolderPath: "Day1",
      viewMode: "browse",
      visibleAssets: [makeAsset({ asset_id: "asset-1" }), makeAsset({ asset_id: "asset-2" })],
      totalAssets: 2,
      assetQueryParams,
      setCenterMode,
      setError,
      triggerJobRefresh,
      ...options,
    }),
  );
  return { ...result, setCenterMode, setError, triggerJobRefresh, assetQueryParams };
}

describe("useImageClusters", () => {
  beforeEach(() => {
    apiMocks.createJob.mockReset();
    apiMocks.getJob.mockReset();
    apiMocks.getGroup.mockReset();
    apiMocks.getSingletons.mockReset();
    apiMocks.backfillEmbeddings.mockReset();
    window.localStorage.clear();
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("starts a search-scope cluster job with current asset ids", async () => {
    const completed = clusterJob();
    apiMocks.createJob.mockResolvedValue(completed);
    apiMocks.getJob.mockResolvedValue(clusterResult(completed));
    const visibleAssets = [makeAsset({ asset_id: "a" }), makeAsset({ asset_id: "b" })];
    const { result, setCenterMode, triggerJobRefresh } = renderClusterHook({ viewMode: "search", visibleAssets });

    await act(async () => {
      await result.current.startClusterAnalysis("strict");
    });

    expect(apiMocks.createJob).toHaveBeenCalledWith(
      expect.objectContaining({
        root_id: "root-1",
        folder_path: "Day1",
        media_types: ["image"],
        camera_model_include: ["Sony"],
        asset_ids: ["a", "b"],
        tightness: "strict",
      }),
    );
    expect(setCenterMode).toHaveBeenCalledWith("cluster");
    expect(triggerJobRefresh).toHaveBeenCalled();
    await waitFor(() => expect(result.current.clusterResult?.cluster_count).toBe(1));
  });

  it("uses browse filters without page, sort, or search asset ids", async () => {
    const completed = clusterJob();
    apiMocks.createJob.mockResolvedValue(completed);
    apiMocks.getJob.mockResolvedValue(clusterResult(completed));
    const { result } = renderClusterHook();

    await act(async () => {
      await result.current.startClusterAnalysis();
    });

    const payload = apiMocks.createJob.mock.calls[0][0];
    expect(payload.asset_ids).toEqual([]);
    expect(payload.root_id).toBe("root-1");
    expect(payload.folder_path).toBe("Day1");
    expect(payload.page).toBeUndefined();
    expect(payload.sort_by).toBeUndefined();
    expect(payload.similarity_preset).toBe("balanced_visual");
    expect(payload.missing_vector_policy).toBe("skip");
    expect(payload.large_scope_policy).toBe("degraded");
  });

  it("adds the selected similarity profile to new cluster jobs", async () => {
    const completed = clusterJob();
    apiMocks.createJob.mockResolvedValue(completed);
    apiMocks.getJob.mockResolvedValue(clusterResult(completed));
    const { result } = renderClusterHook();

    act(() => {
      result.current.setClusterSimilarityPreset("near_duplicate");
      result.current.setClusterSimilarityWeights({ openclip: 10, dinov2: 15, texture: -1 });
    });
    await act(async () => {
      await result.current.startClusterAnalysis();
    });

    const payload = apiMocks.createJob.mock.calls[0][0];
    expect(payload.similarity_preset).toBe("near_duplicate");
    expect(payload.similarity_weights).toEqual({ openclip: 10, dinov2: 15 });
  });

  it("asks before clustering when the current scope has missing vectors", async () => {
    const completed = clusterJob();
    apiMocks.createJob.mockResolvedValue(completed);
    apiMocks.getJob.mockResolvedValue(clusterResult(completed));
    const { result } = renderClusterHook({
      visibleAssets: [makeAsset({ asset_id: "missing-vector", embedding_status: "missing" })],
    });

    await act(async () => {
      await result.current.startClusterAnalysis();
    });

    expect(apiMocks.createJob).not.toHaveBeenCalled();
    expect(result.current.clusterDecisionDialog).toEqual(
      expect.objectContaining({ kind: "missing_vectors", missingVectors: 1 }),
    );

    await act(async () => {
      await result.current.resolveMissingVectorDecision("skip");
    });

    expect(apiMocks.createJob).toHaveBeenCalledWith(expect.objectContaining({ missing_vector_policy: "skip" }));
  });

  it("can generate missing vectors from the confirmation dialog without starting a cluster job", async () => {
    apiMocks.backfillEmbeddings.mockResolvedValue({ queued: true, root_id: "root-1", job_id: "embed-job" });
    const { result, triggerJobRefresh } = renderClusterHook({
      visibleAssets: [makeAsset({ asset_id: "missing-vector", embedding_status: "missing" })],
      viewMode: "search",
    });

    await act(async () => {
      await result.current.startClusterAnalysis();
      await result.current.resolveMissingVectorDecision("generate");
    });

    expect(apiMocks.createJob).not.toHaveBeenCalled();
    expect(apiMocks.backfillEmbeddings).toHaveBeenCalledWith("root-1", "Day1", ["missing-vector"]);
    expect(triggerJobRefresh).toHaveBeenCalledTimes(1);
    expect(result.current.clusterDecisionDialog).toBeNull();
  });

  it("asks before large-scope analysis and sends the selected calculation mode", async () => {
    const completed = clusterJob({ algorithm_mode: "approx", total_images: 3200 });
    apiMocks.createJob.mockResolvedValue(completed);
    apiMocks.getJob.mockResolvedValue(clusterResult(completed));
    const { result } = renderClusterHook({ totalAssets: 3200 });

    await act(async () => {
      await result.current.startClusterAnalysis();
    });

    expect(apiMocks.createJob).not.toHaveBeenCalled();
    expect(result.current.clusterDecisionDialog).toEqual(
      expect.objectContaining({ kind: "large_scope", totalImages: 3200 }),
    );

    await act(async () => {
      await result.current.resolveLargeScopeDecision("full");
    });

    expect(apiMocks.createJob).toHaveBeenCalledWith(expect.objectContaining({ large_scope_policy: "full" }));
  });

  it("reuses the confirmed missing-vector policy when changing tightness from a result", async () => {
    const completed = clusterJob();
    apiMocks.createJob.mockResolvedValue(completed);
    apiMocks.getJob.mockResolvedValue(clusterResult(completed));
    const { result } = renderClusterHook({
      visibleAssets: [makeAsset({ asset_id: "missing-vector", embedding_status: "missing" })],
    });

    await act(async () => {
      await result.current.startClusterAnalysis();
      await result.current.resolveMissingVectorDecision("skip");
    });
    apiMocks.createJob.mockClear();

    await act(async () => {
      await result.current.setClusterTightnessAndRestart("loose");
    });

    expect(result.current.clusterDecisionDialog).toBeNull();
    expect(apiMocks.createJob).toHaveBeenCalledWith(
      expect.objectContaining({
        tightness: "loose",
        missing_vector_policy: "skip",
      }),
    );
  });

  it("reuses the confirmed large-scope policy when refreshing a result", async () => {
    const completed = clusterJob({ algorithm_mode: "approx", total_images: 3200 });
    apiMocks.createJob.mockResolvedValue(completed);
    apiMocks.getJob.mockResolvedValue(clusterResult(completed));
    const { result } = renderClusterHook({ totalAssets: 3200 });

    await act(async () => {
      await result.current.startClusterAnalysis();
      await result.current.resolveLargeScopeDecision("full");
    });
    apiMocks.createJob.mockClear();

    await act(async () => {
      await result.current.refreshClusterAnalysis();
    });

    expect(result.current.clusterDecisionDialog).toBeNull();
    expect(apiMocks.createJob).toHaveBeenCalledWith(expect.objectContaining({ large_scope_policy: "full" }));
  });

  it("loads cluster pages and backfills missing vectors for the current scope", async () => {
    const completed = clusterJob();
    const page = { job_id: "cluster-job-1", cluster_id: "cluster-1", page: 1, page_size: 80, total: 1, nodes: [], edges: [] };
    const singletonPage = { job_id: "cluster-job-1", cluster_id: "singletons", page: 1, page_size: 80, total: 1, nodes: [], edges: [] };
    apiMocks.createJob.mockResolvedValue(completed);
    apiMocks.getJob.mockResolvedValue(clusterResult(completed));
    apiMocks.getGroup.mockResolvedValue(page);
    apiMocks.getSingletons.mockResolvedValue(singletonPage);
    apiMocks.backfillEmbeddings.mockResolvedValue({ queued: true, root_id: "root-1", job_id: "embed-job" });
    const { result, triggerJobRefresh } = renderClusterHook({ viewMode: "search", visibleAssets: [makeAsset({ asset_id: "asset-a" })] });

    await act(async () => {
      await result.current.startClusterAnalysis();
      await result.current.loadClusterPage("cluster-1", 1);
      await result.current.loadSingletonPage(1);
      await result.current.backfillMissingVectorsForCurrentScope();
    });

    expect(result.current.clusterPages["cluster-1"]).toEqual(page);
    expect(result.current.singletonPage).toEqual(singletonPage);
    expect(apiMocks.backfillEmbeddings).toHaveBeenCalledWith("root-1", "Day1", ["asset-a"]);
    expect(triggerJobRefresh).toHaveBeenCalledTimes(2);
  });

  it("reopens the latest cluster graph without creating a duplicate job", async () => {
    const completed = clusterJob();
    apiMocks.createJob.mockResolvedValue(completed);
    apiMocks.getJob.mockResolvedValue(clusterResult(completed));
    const { result, setCenterMode } = renderClusterHook();

    await act(async () => {
      await result.current.startClusterAnalysis();
      await result.current.openOrStartClusterGraph();
    });

    expect(apiMocks.createJob).toHaveBeenCalledTimes(1);
    expect(setCenterMode).toHaveBeenLastCalledWith("cluster");
  });

  it("clears the previous polling timer when restarting analysis", async () => {
    vi.useFakeTimers();
    const running = clusterJob({ job_id: "cluster-job-running", status: "running", scan_phase: "vector_loading", result_ready: false });
    const completed = clusterJob({ job_id: "cluster-job-completed" });
    apiMocks.createJob.mockResolvedValueOnce(running).mockResolvedValueOnce(completed);
    apiMocks.getJob.mockResolvedValue(clusterResult(completed));
    const { result } = renderClusterHook();

    await act(async () => {
      await result.current.startClusterAnalysis("standard");
      await result.current.startClusterAnalysis("loose");
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });

    expect(apiMocks.getJob).toHaveBeenCalledTimes(1);
    expect(apiMocks.getJob).toHaveBeenCalledWith("cluster-job-completed");
  });

  it("ignores an old in-flight poll after a new job owns the lifecycle", async () => {
    vi.useFakeTimers();
    const oldRunning = clusterJob({
      job_id: "cluster-job-old",
      status: "running",
      scan_phase: "vector_loading",
      result_ready: false,
    });
    const newRunning = clusterJob({
      job_id: "cluster-job-new",
      status: "running",
      scan_phase: "vector_loading",
      result_ready: false,
    });
    const newCompleted = clusterJob({ job_id: "cluster-job-new" });
    const oldPoll = deferred<ImageClusterResult>();
    apiMocks.createJob.mockResolvedValueOnce(oldRunning).mockResolvedValueOnce(newRunning);
    apiMocks.getJob.mockImplementationOnce(() => oldPoll.promise).mockResolvedValueOnce(clusterResult(newCompleted));
    const { result } = renderClusterHook();

    await act(async () => {
      await result.current.startClusterAnalysis("standard");
    });
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(apiMocks.getJob).toHaveBeenLastCalledWith("cluster-job-old");

    await act(async () => {
      await result.current.startClusterAnalysis("loose");
    });
    expect(result.current.clusterJob?.job_id).toBe("cluster-job-new");

    await act(async () => {
      oldPoll.resolve(clusterResult(oldRunning));
      await oldPoll.promise;
    });
    expect(result.current.clusterJob?.job_id).toBe("cluster-job-new");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(apiMocks.getJob).toHaveBeenCalledTimes(2);
    expect(apiMocks.getJob).toHaveBeenNthCalledWith(2, "cluster-job-new");
    expect(result.current.clusterJob?.job_id).toBe("cluster-job-new");
    expect(result.current.clusterJob?.status).toBe("completed");
  });

  it("ignores an old create response that resolves after a newer job", async () => {
    vi.useFakeTimers();
    const oldRunning = clusterJob({
      job_id: "cluster-job-old",
      status: "running",
      scan_phase: "vector_loading",
      result_ready: false,
    });
    const newRunning = clusterJob({
      job_id: "cluster-job-new",
      status: "running",
      scan_phase: "vector_loading",
      result_ready: false,
    });
    const oldCreate = deferred<ImageClusterJob>();
    apiMocks.createJob.mockImplementationOnce(() => oldCreate.promise).mockResolvedValueOnce(newRunning);
    apiMocks.getJob.mockResolvedValue(clusterResult(clusterJob({ job_id: "cluster-job-new" })));
    const { result } = renderClusterHook();
    let oldStart!: Promise<ImageClusterJob | null>;

    act(() => {
      oldStart = result.current.startClusterAnalysis("standard");
    });
    await act(async () => {
      await result.current.startClusterAnalysis("loose");
    });
    expect(result.current.clusterJob?.job_id).toBe("cluster-job-new");

    await act(async () => {
      oldCreate.resolve(oldRunning);
      await oldStart;
    });
    expect(result.current.clusterJob?.job_id).toBe("cluster-job-new");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(apiMocks.getJob).toHaveBeenCalledTimes(1);
    expect(apiMocks.getJob).toHaveBeenCalledWith("cluster-job-new");
  });

  it("keeps the previous tightness when restarting analysis fails", async () => {
    apiMocks.createJob.mockRejectedValue(new Error("创建失败"));
    const { result, setError } = renderClusterHook();

    await act(async () => {
      await result.current.setClusterTightnessAndRestart("loose");
    });

    expect(result.current.clusterTightness).toBe("standard");
    expect(setError).toHaveBeenCalledWith("创建失败");
  });

  it("clears stale outer errors after a successful cluster restart", async () => {
    const completed = clusterJob();
    apiMocks.createJob.mockRejectedValueOnce(new Error("创建失败")).mockResolvedValueOnce(completed);
    apiMocks.getJob.mockResolvedValue(clusterResult(completed));
    const { result, setError } = renderClusterHook();

    await act(async () => {
      await result.current.startClusterAnalysis();
    });
    expect(setError).toHaveBeenCalledWith("创建失败");

    await act(async () => {
      await result.current.startClusterAnalysis();
    });

    expect(result.current.clusterError).toBe("");
    expect(result.current.clusterResult?.cluster_count).toBe(1);
    expect(setError).toHaveBeenLastCalledWith("");
  });

  it("surfaces cluster page loading failures", async () => {
    const completed = clusterJob();
    apiMocks.createJob.mockResolvedValue(completed);
    apiMocks.getJob.mockResolvedValue(clusterResult(completed));
    apiMocks.getGroup.mockRejectedValue(new Error("分页失败"));
    apiMocks.getSingletons.mockRejectedValue(new Error("未成簇失败"));
    const { result, setError } = renderClusterHook();

    await act(async () => {
      await result.current.startClusterAnalysis();
      await result.current.loadClusterPage("cluster-1", 1);
      await result.current.loadSingletonPage(1);
    });

    expect(result.current.clusterPages["cluster-1"]).toBeUndefined();
    expect(result.current.singletonPage).toBeNull();
    expect(setError).toHaveBeenCalledWith("分页失败");
    expect(setError).toHaveBeenCalledWith("未成簇失败");
    expect(result.current.clusterError).toBe("未成簇失败");
  });

  it("clears page loading errors after a successful retry", async () => {
    const completed = clusterJob();
    const page = { job_id: "cluster-job-1", cluster_id: "cluster-1", page: 1, page_size: 80, total: 1, nodes: [], edges: [] };
    apiMocks.createJob.mockResolvedValue(completed);
    apiMocks.getJob.mockResolvedValue(clusterResult(completed));
    apiMocks.getGroup.mockRejectedValueOnce(new Error("分页失败")).mockResolvedValueOnce(page);
    const { result } = renderClusterHook();

    await act(async () => {
      await result.current.startClusterAnalysis();
      await result.current.loadClusterPage("cluster-1", 1);
    });
    expect(result.current.clusterError).toBe("分页失败");

    await act(async () => {
      await result.current.loadClusterPage("cluster-1", 1);
    });

    expect(result.current.clusterError).toBe("");
    expect(result.current.clusterPages["cluster-1"]).toEqual(page);
  });

  it("clears stale cluster errors after a successful job refresh", async () => {
    const completed = clusterJob();
    apiMocks.createJob.mockResolvedValue(completed);
    apiMocks.getJob.mockResolvedValue(clusterResult(completed));
    apiMocks.getGroup.mockRejectedValueOnce(new Error("分页失败"));
    const { result } = renderClusterHook();

    await act(async () => {
      await result.current.startClusterAnalysis();
      await result.current.loadClusterPage("cluster-1", 1);
    });
    expect(result.current.clusterError).toBe("分页失败");

    await act(async () => {
      await result.current.refreshClusterJob("cluster-job-1");
    });

    expect(result.current.clusterError).toBe("");
  });

  it("clears the current cluster result and returns to grid when the scope key changes", async () => {
    const completed = clusterJob();
    apiMocks.createJob.mockResolvedValue(completed);
    apiMocks.getJob.mockResolvedValue(clusterResult(completed));
    const setCenterMode = vi.fn();
    const setError = vi.fn();
    const triggerJobRefresh = vi.fn();
    const { result, rerender } = renderHook(
      ({ selectedFolderPath }: { selectedFolderPath: string }) =>
        useImageClusters({
          isLibraryWorkspace: true,
          selectedRootId: "root-1",
          selectedFolderPath,
          viewMode: "browse",
          visibleAssets: [makeAsset({ asset_id: "asset-1" }), makeAsset({ asset_id: "asset-2" })],
          totalAssets: 2,
          assetQueryParams: () => ({
            root_id: "root-1",
            folder_path: selectedFolderPath,
            media_types: ["image"],
            page: 1,
            page_size: 120,
            sort_by: "filename",
            sort_dir: "asc",
          }),
          setCenterMode,
          setError,
          triggerJobRefresh,
        }),
      { initialProps: { selectedFolderPath: "Day1" } },
    );

    await act(async () => {
      await result.current.startClusterAnalysis();
    });
    await waitFor(() => expect(result.current.clusterResult?.cluster_count).toBe(1));

    rerender({ selectedFolderPath: "Day2" });

    expect(result.current.clusterResult).toBeNull();
    expect(result.current.clusterJob).toBeNull();
    expect(result.current.clusterPages).toEqual({});
    expect(setCenterMode).toHaveBeenLastCalledWith("grid");
  });

  it("does not restore an old polling result after the scope is cleared", async () => {
    vi.useFakeTimers();
    const running = clusterJob({
      job_id: "cluster-job-old",
      status: "running",
      scan_phase: "vector_loading",
      result_ready: false,
    });
    const oldPoll = deferred<ImageClusterResult>();
    apiMocks.createJob.mockResolvedValue(running);
    apiMocks.getJob.mockImplementation(() => oldPoll.promise);
    const setCenterMode = vi.fn();
    const setError = vi.fn();
    const triggerJobRefresh = vi.fn();
    const { result, rerender } = renderHook(
      ({ selectedFolderPath }: { selectedFolderPath: string }) =>
        useImageClusters({
          isLibraryWorkspace: true,
          selectedRootId: "root-1",
          selectedFolderPath,
          viewMode: "browse",
          visibleAssets: [makeAsset({ asset_id: "asset-1" }), makeAsset({ asset_id: "asset-2" })],
          totalAssets: 2,
          assetQueryParams: () => ({
            root_id: "root-1",
            folder_path: selectedFolderPath,
            media_types: ["image"],
          }),
          setCenterMode,
          setError,
          triggerJobRefresh,
        }),
      { initialProps: { selectedFolderPath: "Day1" } },
    );

    await act(async () => {
      await result.current.startClusterAnalysis();
    });
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(apiMocks.getJob).toHaveBeenCalledWith("cluster-job-old");

    rerender({ selectedFolderPath: "Day2" });
    expect(result.current.clusterJob).toBeNull();

    await act(async () => {
      oldPoll.resolve(clusterResult(clusterJob({ job_id: "cluster-job-old" })));
      await oldPoll.promise;
    });

    expect(result.current.clusterResult).toBeNull();
    expect(result.current.clusterJob).toBeNull();
    expect(setCenterMode).toHaveBeenLastCalledWith("grid");
  });

  it("does not resume polling when an in-flight response resolves after unmount", async () => {
    vi.useFakeTimers();
    const running = clusterJob({
      job_id: "cluster-job-old",
      status: "running",
      scan_phase: "vector_loading",
      result_ready: false,
    });
    const oldPoll = deferred<ImageClusterResult>();
    apiMocks.createJob.mockResolvedValue(running);
    apiMocks.getJob.mockImplementationOnce(() => oldPoll.promise).mockResolvedValue(clusterResult(running));
    const { result, unmount } = renderClusterHook();

    await act(async () => {
      await result.current.startClusterAnalysis();
    });
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(apiMocks.getJob).toHaveBeenCalledTimes(1);

    unmount();
    await act(async () => {
      oldPoll.resolve(clusterResult(running));
      await oldPoll.promise;
      await vi.advanceTimersByTimeAsync(1000);
    });

    expect(apiMocks.getJob).toHaveBeenCalledTimes(1);
  });

  it("surfaces cluster polling failures and stops the busy state", async () => {
    vi.useFakeTimers();
    apiMocks.createJob.mockResolvedValue(
      clusterJob({
        status: "running",
        scan_phase: "vector_loading",
        result_ready: false,
      }),
    );
    apiMocks.getJob.mockRejectedValue(new Error("刷新失败"));
    const { result, setError } = renderClusterHook();

    await act(async () => {
      await result.current.startClusterAnalysis();
    });
    expect(result.current.clusterBusy).toBe(true);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });

    expect(result.current.clusterBusy).toBe(false);
    expect(result.current.clusterError).toBe("刷新失败");
    expect(setError).toHaveBeenCalledWith("刷新失败");
  });

  it("uses a generic message when a failed cluster job has no error detail", async () => {
    vi.useFakeTimers();
    apiMocks.createJob.mockResolvedValue(
      clusterJob({
        status: "running",
        scan_phase: "vector_loading",
        result_ready: false,
      }),
    );
    apiMocks.getJob.mockResolvedValue(
      clusterResult(
        clusterJob({
          status: "failed",
          scan_phase: "failed",
          result_ready: false,
          error_message: null,
        }),
      ),
    );
    const { result, setError } = renderClusterHook();

    await act(async () => {
      await result.current.startClusterAnalysis();
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });

    expect(result.current.clusterBusy).toBe(false);
    expect(result.current.clusterError).toBe("聚类分析失败，请重新分析。");
    expect(setError).toHaveBeenCalledWith("聚类分析失败，请重新分析。");
  });
});
