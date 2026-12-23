import { describe, expect, it } from "vitest";
import {
  toImageClusterActionBatch,
  toImageClusterBulkDecisionRequest,
  toImageClusterCreateRequest,
  toImageClusterDecisionRequest,
  toImageClusterDecisionResponse,
  toImageClusterExplanation,
  toImageClusterGroup,
  toImageClusterGroupPage,
  toImageClusterJob,
  toImageClusterRefreshRequest,
  toImageClusterRefreshResponse,
  toImageClusterResult,
  toImageClusterRun,
  toImageClusterRunGroups,
  toImageClusterSaveCollectionRequest,
  toImageClusterTagGroupRequest,
} from "../adapters";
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

type WireAsset = WireImageClusterGroup["preview_nodes"][number]["asset"];

function runtimeValue<T>(value: unknown): T {
  return value as T;
}

function wireAsset(overrides: Partial<WireAsset> = {}): WireAsset {
  return {
    asset_id: "asset-1",
    root_id: "root-1",
    relative_path: "photos/one.jpg",
    size_bytes: 123,
    mtime_ns: 456,
    file_format: "jpg",
    media_type: "image",
    scan_status: "ready",
    updated_at: "2026-07-10T00:00:00Z",
    ...overrides,
  };
}

function wireJob(overrides: Partial<WireImageClusterJob> = {}): WireImageClusterJob {
  return {
    job_id: "job-1",
    root_id: "root-1",
    status: "completed",
    scan_phase: "result_ready",
    tightness: "standard",
    result_ready: true,
    ...overrides,
  };
}

function wireGroup(overrides: Partial<WireImageClusterGroup> = {}): WireImageClusterGroup {
  return {
    cluster_id: "cluster-1",
    label: "Group 1",
    size: 1,
    preview_nodes: [],
    preview_edges: [],
    edge_count: 0,
    ...overrides,
  };
}

function wireResult(overrides: Partial<WireImageClusterResult> = {}): WireImageClusterResult {
  return {
    job: wireJob(),
    tightness: "standard",
    total_images: 1,
    vector_images: 1,
    missing_vectors: 0,
    clustered_images: 0,
    singleton_images: 1,
    cluster_count: 0,
    clusters: [],
    singletons: { count: 1, preview_nodes: [] },
    ...overrides,
  };
}

function wireRun(overrides: Partial<WireImageClusterRun> = {}): WireImageClusterRun {
  return {
    run_id: "run-1",
    root_id: "root-1",
    scope_hash: "scope-hash",
    scope_label: "Current view",
    settings_hash: "settings-hash",
    model_id: "model-1",
    qdrant_collection: "assets",
    tightness: "standard",
    similarity_preset: "balanced_visual",
    status: "ready",
    generated_at: "2026-07-10T00:00:00Z",
    ...overrides,
  };
}

describe("image cluster outbound adapters", () => {
  it("applies required create defaults, preserves optional omission, filters weights, and clones arrays", () => {
    const mediaTypes = ["image"];
    const assetIds = ["asset-1"];
    const weights = {
      openclip: 0,
      dinov2: 0.1,
      color: 0.2,
      near_duplicate_hash: 0.3,
      composition_edges: 0.4,
      crop_local: 0.5,
      texture: 0.6,
      exif_time_device: 0.7,
      future_weight: 99,
    };
    const payload = { root_id: "root-1", media_types: mediaTypes, asset_ids: assetIds, similarity_weights: weights };

    const request = toImageClusterCreateRequest(payload);

    expect(request).toEqual({
      root_id: "root-1",
      media_types: ["image"],
      asset_ids: ["asset-1"],
      tightness: "standard",
      similarity_preset: "balanced_visual",
      similarity_weights: {
        openclip: 0,
        dinov2: 0.1,
        color: 0.2,
        near_duplicate_hash: 0.3,
        composition_edges: 0.4,
        crop_local: 0.5,
        texture: 0.6,
        exif_time_device: 0.7,
      },
      missing_vector_policy: "skip",
      large_scope_policy: "degraded",
    });
    expect(request.media_types).not.toBe(mediaTypes);
    expect(request.asset_ids).not.toBe(assetIds);
    expect(request.similarity_weights).not.toBe(weights);
    expect(weights).toHaveProperty("future_weight", 99);
    expect(toImageClusterCreateRequest({ root_id: "root-1", folder_path: null, similarity_weights: null })).toEqual({
      root_id: "root-1",
      folder_path: null,
      tightness: "standard",
      similarity_preset: "balanced_visual",
      similarity_weights: null,
      missing_vector_policy: "skip",
      large_scope_policy: "degraded",
    });

    expect(
      toImageClusterCreateRequest({
        root_id: "root-1",
        similarity_weights: { openclip: -1, dinov2: Number.NaN, color: Number.POSITIVE_INFINITY, texture: 0 },
      }).similarity_weights,
    ).toEqual({ texture: 0 });
  });

  it("clones open payloads and request arrays without mutating callers", () => {
    const nested = { keep: true };
    const payload = { note: "review", nested };
    const groupIds = ["group-1"];
    const assetIds = ["asset-1"];
    const tags = ["pick"];

    const decision = toImageClusterDecisionRequest("review", payload);
    const bulk = toImageClusterBulkDecisionRequest(groupIds, "ignore", payload);
    const save = toImageClusterSaveCollectionRequest({ mode: "existing", collection_id: "collection-1", asset_ids: assetIds });
    const tag = toImageClusterTagGroupRequest({ mode: "append", tags, asset_ids: assetIds });

    expect(decision).toEqual({ decision: "review", payload });
    expect(decision.payload).not.toBe(payload);
    expect(decision.payload?.nested).toBe(nested);
    expect(bulk.group_ids).not.toBe(groupIds);
    expect(bulk.payload).not.toBe(payload);
    expect(save.asset_ids).not.toBe(assetIds);
    expect(save).not.toHaveProperty("collection_name");
    expect(tag.asset_ids).not.toBe(assetIds);
    expect(tag.tags).not.toBe(tags);
    expect(groupIds).toEqual(["group-1"]);
    expect(assetIds).toEqual(["asset-1"]);
    expect(tags).toEqual(["pick"]);
    expect(toImageClusterSaveCollectionRequest({ mode: "create", collection_name: null })).toEqual({
      mode: "create",
      collection_name: null,
    });
    expect(toImageClusterTagGroupRequest({ mode: "remove", tags: [], asset_ids: null })).toEqual({
      mode: "remove",
      tags: [],
      asset_ids: null,
    });
    expect(toImageClusterRefreshRequest()).toEqual({ mode: "incremental" });
  });
});

describe("image cluster inbound adapters", () => {
  it("normalizes a sparse job, narrows enums, strips unknown fields, and clones progress", () => {
    const progress = { phase: "scan", nested: { current: 2 } };
    const input = wireJob({
      tightness: "future" as WireImageClusterJob["tightness"],
      algorithm_mode: "future",
      progress,
      future_field: "drop-me",
    });

    const job = toImageClusterJob(input);

    expect(job).toEqual({
      job_id: "job-1",
      root_id: "root-1",
      status: "completed",
      scan_phase: "result_ready",
      run_id: null,
      tightness: "standard",
      similarity_profile: null,
      algorithm_mode: null,
      result_ready: true,
      result_path: null,
      total_images: null,
      vector_images: null,
      missing_vectors: null,
      clustered_images: null,
      singleton_images: null,
      cluster_count: null,
      error_message: null,
      progress,
    });
    expect(job).not.toHaveProperty("future_field");
    expect(job.progress).not.toBe(progress);
    expect(job.progress?.nested).toBe(progress.nested);
  });

  it("privately converts assets, supplies collection defaults, and does not retain wire objects", () => {
    const tags = ["source"];
    const metadata = { rating: "5" };
    const segment = { kind: "shot", custom: 1 };
    const inputAsset = wireAsset({
      root_name: null,
      file_status: "future",
      embedding_status: "future",
      tags,
      metadata,
      segments: [segment],
      score: null,
      future_asset_field: "drop-me",
    });
    const input = wireGroup({
      status: "future" as WireImageClusterGroup["status"],
      preview_nodes: [
        {
          asset: inputAsset,
          role: "future" as WireImageClusterGroup["preview_nodes"][number]["role"],
        },
      ],
      future_group_field: true,
    });

    const group = toImageClusterGroup(input);
    const asset = group.preview_nodes[0].asset;

    expect(group).toMatchObject({
      group_id: null,
      canonical_group_id: null,
      status: null,
      reviewed: null,
      collection_id: null,
      average_similarity: null,
      max_similarity: null,
      representative_asset_id: null,
    });
    expect(group).not.toHaveProperty("future_group_field");
    expect(group.preview_nodes[0]).toMatchObject({ role: "member", similarity_to_representative: null });
    expect(asset).toMatchObject({
      asset_id: "asset-1",
      root_name: "",
      tags: ["source"],
      metadata: { rating: "5" },
      segments: [{ kind: "shot", custom: 1 }],
    });
    expect(asset.file_status).toBeUndefined();
    expect(asset.embedding_status).toBeUndefined();
    expect(asset.score).toBeUndefined();
    expect(asset).not.toHaveProperty("future_asset_field");
    expect(asset.tags).not.toBe(tags);
    expect(asset.metadata).not.toBe(metadata);
    expect(asset.segments).not.toBe(inputAsset.segments);
    expect(asset.segments?.[0]).not.toBe(segment);
  });

  it("filters numeric records and clones open run summaries", () => {
    const summary = { candidate_count: 4, nested: { source: "cache" } };
    const input = wireRun({
      similarity_weights: { valid: 0.5, zero: 0, negative: -1, text: "bad", infinite: Number.POSITIVE_INFINITY },
      status_counts: { active: 2, ignored: 0, text: runtimeValue<number>("bad"), nan: Number.NaN },
      summary,
      warnings: undefined,
      future_run_field: "drop-me",
    });

    const run = toImageClusterRun(input);

    expect(run.similarity_weights).toEqual({ valid: 0.5, zero: 0, negative: -1 });
    expect(run.status_counts).toEqual({ active: 2, ignored: 0 });
    expect(run.summary).toEqual(summary);
    expect(run.summary).not.toBe(summary);
    expect(run.summary.nested).toBe(summary.nested);
    expect(run.warnings).toEqual([]);
    expect(run).toMatchObject({ job_id: null, algorithm_mode: null, created_at: null, updated_at: null });
    expect(run).not.toHaveProperty("future_run_field");
  });

  it("converts a result tree with stable arrays, nullable fields, numeric maps, and narrowed enums", () => {
    const input = wireResult({
      algorithm_mode: "unexpected",
      missing_vector_policy: "future" as WireImageClusterResult["missing_vector_policy"],
      large_scope_policy: "future" as WireImageClusterResult["large_scope_policy"],
      feature_availability: [
        { feature_id: "openclip", label: "OpenCLIP", available: false, future_feature_field: "drop-me" },
      ],
      weighted_similarity_summary: {
        active_weight_total: 1,
        normalized_weights: { openclip: 1, text: runtimeValue<number>("bad"), infinite: Number.POSITIVE_INFINITY },
      },
      map_layout: { method: "pca", coordinate_space: "unit_square", point_count: 1 },
      map_nodes: [
        {
          asset_id: "asset-1",
          role: "singleton",
          asset: wireAsset(),
          x: 0.25,
          y: 0.75,
          z: runtimeValue<number>(undefined),
        },
      ],
      map_edges: [{ source_asset_id: "asset-1", target_asset_id: "asset-2", similarity: 0.8 }],
      clusters: [wireGroup()],
      warnings: undefined,
      future_result_field: true,
    });

    const result = toImageClusterResult(input);

    expect(result).toMatchObject({
      run_id: null,
      generated_at: null,
      scope_label: null,
      scope_hash: null,
      model_id: null,
      qdrant_collection: null,
      similarity_profile: null,
      missing_vector_policy: null,
      large_scope_policy: null,
      algorithm_mode: null,
      stale: null,
      warnings: [],
    });
    expect(result.feature_availability).toEqual([
      {
        feature_id: "openclip",
        label: "OpenCLIP",
        available: false,
        reason: null,
        available_images: null,
        missing_images: null,
      },
    ]);
    expect(result.weighted_similarity_summary).toEqual({
      active_weight_total: 1,
      normalized_weights: { openclip: 1 },
      note: null,
    });
    expect(result.map_layout).toEqual({ method: "pca", random_seed: null, coordinate_space: "unit_square", point_count: 1 });
    expect(result.map_nodes[0]).toMatchObject({ cluster_id: null, role: "singleton", z: 0.5, similarity_to_representative: null });
    expect(result.map_nodes[0].asset).not.toBe(input.map_nodes?.[0].asset);
    expect(result.map_edges[0]).toMatchObject({ cluster_id: null });
    expect(result.clusters[0]).not.toBe(input.clusters[0]);
    expect(result).not.toHaveProperty("future_result_field");
  });

  it("normalizes actions and explanations while cloning open result records", () => {
    const actionResult = { collection_id: "collection-1", nested: { added: 2 } };
    const actionInput: WireImageClusterBulkAction = {
      run_id: "run-1",
      action: "tag_append",
      status: "partial",
      updated_count: 1,
      added_count: 2,
      skipped_count: 3,
      failed: [{ asset_id: "asset-2", error: "offline", future_failure_field: true }],
      result: actionResult,
      future_action_field: "drop-me",
    };
    const explanationInput: WireImageClusterExplanation = {
      run_id: "run-1",
      group_id: "group-1",
      summary: "Similar color and composition",
      edges: [
        {
          source_asset_id: "asset-1",
          target_asset_id: "asset-2",
          similarity: 0.9,
          explanation: {
            source_asset_id: "asset-1",
            target_asset_id: "asset-2",
            similarity: 0.9,
            features: [
              {
                feature_id: "color",
                label: "Color",
                weight: 0.4,
                normalized_weight: 0.5,
                contribution: 0.45,
                available: true,
                future_feature_field: "drop-me",
              },
            ],
          },
          future_edge_field: "drop-me",
        },
      ],
      future_explanation_field: "drop-me",
    };

    const action = toImageClusterActionBatch(actionInput);
    const explanation = toImageClusterExplanation(explanationInput);

    expect(action).toEqual({
      batch_id: null,
      run_id: "run-1",
      action: "tag_append",
      status: "partial",
      updated_count: 1,
      added_count: 2,
      skipped_count: 3,
      failed: [{ asset_id: "asset-2", group_id: null, error: "offline" }],
      result: actionResult,
    });
    expect(action.result).not.toBe(actionResult);
    expect(action.result.nested).toBe(actionResult.nested);
    expect(action).not.toHaveProperty("future_action_field");
    expect(explanation).toEqual({
      run_id: "run-1",
      group_id: "group-1",
      representative_asset_id: null,
      summary: "Similar color and composition",
      edges: [
        {
          source_asset_id: "asset-1",
          target_asset_id: "asset-2",
          similarity: 0.9,
          explanation: {
            source_asset_id: "asset-1",
            target_asset_id: "asset-2",
            similarity: 0.9,
            features: [
              {
                feature_id: "color",
                label: "Color",
                weight: 0.4,
                raw_score: null,
                normalized_weight: 0.5,
                contribution: 0.45,
                available: true,
              },
            ],
            missing_features: [],
            summary: null,
            caveats: [],
          },
        },
      ],
      warnings: [],
    });
    expect(explanation).not.toHaveProperty("future_explanation_field");
  });

  it("converts endpoint wrapper shapes and refresh responses", () => {
    const pageInput: WireImageClusterGroupPage = {
      job_id: "job-1",
      cluster_id: "cluster-1",
      page: 1,
      page_size: 80,
      total: 0,
      nodes: [],
      edges: [],
    };
    const runGroupsInput: WireImageClusterRunGroups = {
      run: wireRun(),
      page: 1,
      page_size: 25,
      total: 1,
      items: [wireGroup()],
    };
    const decisionInput: WireImageClusterDecisionResponse = {
      run_id: "run-1",
      decision: "ignore",
    };
    const refreshInput: WireImageClusterRefreshResponse = {
      run_id: "run-1",
      mode: "full",
      requires_full_rerun: true,
      message: "Queued",
    };

    expect(toImageClusterGroupPage(pageInput)).toEqual(pageInput);
    expect(toImageClusterRunGroups(runGroupsInput)).toMatchObject({ page: 1, page_size: 25, total: 1 });
    expect(toImageClusterRunGroups(runGroupsInput).items[0]).not.toBe(runGroupsInput.items[0]);
    expect(toImageClusterDecisionResponse(decisionInput)).toEqual({
      decision_id: null,
      run_id: "run-1",
      group_id: null,
      decision: "ignore",
      group: null,
      target_type: null,
      target_key: null,
    });
    expect(toImageClusterRefreshResponse(refreshInput)).toEqual(refreshInput);
  });
});
