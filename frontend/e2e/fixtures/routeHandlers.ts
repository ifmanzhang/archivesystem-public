import type { Route } from "@playwright/test";
import { allAssets } from "./mockAssets";
import { mockRuntimeFailureJobs, routeRuntimeFailureApi } from "./mockFailureWorkbench";
import { routeImageClusterApi } from "./mockImageClusters";
import type { MockState } from "./mockState";
import {
  cleanupPlan,
  corsHeaders,
  metadataFacets,
  mockCopyJob,
  mockJob,
  diagnosticReport,
  savedViewsList,
  rootTree,
  status,
  storageHealth,
  storageSummary,
  thumbnailSvg,
  visibleAssetsForFolder,
} from "./mockResponses";

export async function routeMock(route: Route, state: MockState) {
  const request = route.request();
  const url = new URL(request.url());
  if (!url.pathname.startsWith("/api/")) {
    await route.continue();
    return;
  }
  if (url.hostname !== "127.0.0.1" || !["5174", "8001"].includes(url.port)) {
    await route.fallback();
    return;
  }
  if (request.method() === "OPTIONS") {
    await route.fulfill({ status: 204, headers: corsHeaders() });
    return;
  }

  const json = (body: unknown, statusCode = 200) =>
    route.fulfill({
      status: statusCode,
      headers: { ...corsHeaders(), "content-type": "application/json" },
      body: JSON.stringify(body),
    });

  if (url.pathname === "/api/status") return json(status);
  if (url.pathname === "/api/roots/tree") return json(rootTree);
  if (url.pathname === "/api/jobs") {
    if (state.withFailures) return json(mockRuntimeFailureJobs(state));
    return json(state.jobStatus ? [mockJob(state.jobStatus)] : []);
  }
  if (url.pathname === "/api/tags") return json([{ tag: "selected", count: 2 }]);
  if (url.pathname === "/api/collections") return json([{ collection_id: "col_1", name: "Selects", count: 1, created_at: "2026-01-01" }]);
  if (url.pathname === "/api/saved-views") return json(savedViewsList());
  if (url.pathname === "/api/adjustment-presets") return json([]);
  if (url.pathname === "/api/metadata/facets") return json(metadataFacets());
  if (url.pathname === "/api/index/coverage") {
    return json({ model_id: "test_model", qdrant_collection: "test_collection", indexed_images: 3, total_images: 3, missing_images: 0 });
  }
  if (url.pathname === "/api/thumbnails/coverage") {
    return json({ generated_images: 3, total_images: 3, missing_images: 0 });
  }
  if (url.pathname === "/api/metadata/coverage") {
    return json({ read_images: 2, total_images: 3, missing_images: 1 });
  }
  if (url.pathname === "/api/relink/candidates") return json([]);

  if (url.pathname === "/api/jobs/copy-verify") {
    if (request.method() === "POST") {
      state.copyJobStatus = "running";
      return json(mockCopyJob("running"));
    }
    state.copyJobsCalls += 1;
    return json(state.copyJobStatus ? [mockCopyJob(state.copyJobStatus)] : []);
  }
  const copyJobMatch = url.pathname.match(/^\/api\/jobs\/copy-verify\/([^/]+)$/);
  if (copyJobMatch) {
    state.copyJobDetailCalls += 1;
    return json(mockCopyJob(state.copyJobStatus || "running"));
  }
  if (url.pathname === "/api/jobs/copy-verify/copy_1/pause") {
    state.copyPauseCalls += 1;
    state.copyJobStatus = "paused";
    return json(mockCopyJob("paused"));
  }
  if (url.pathname === "/api/jobs/copy-verify/copy_1/resume") {
    state.copyResumeCalls += 1;
    state.copyJobStatus = "running";
    return json(mockCopyJob("running"));
  }
  if (url.pathname === "/api/jobs/copy-verify/copy_1/cancel") {
    state.copyCancelCalls += 1;
    state.copyJobStatus = "cancelled";
    return json(mockCopyJob("cancelled"));
  }
  if (await routeRuntimeFailureApi(route, state, url, json)) return;
  if (await routeImageClusterApi(route, state, url, json)) return;

  const assetDetailMatch = url.pathname.match(/^\/api\/assets\/([^/]+)$/);
  if (assetDetailMatch) {
    const detail = allAssets.find((item) => item.asset_id === assetDetailMatch[1]);
    return json(detail ?? {});
  }
  const fullPreviewMatch = url.pathname.match(/^\/api\/assets\/([^/]+)\/full-preview$/);
  if (fullPreviewMatch) {
    let payload: { mode?: string } | undefined;
    try {
      payload = request.postDataJSON() as { mode?: string };
    } catch {
      payload = undefined;
    }
    state.fullPreviewRequests.push({ assetId: fullPreviewMatch[1], mode: payload?.mode });
    return json({
      asset_id: fullPreviewMatch[1],
      status: "ready",
      artifact_type: "full_preview",
      generation_method: payload?.mode === "raw_full_decode" ? "raw_full_decode" : "best",
      cached: false,
    });
  }
  const adjustmentsMatch = url.pathname.match(/^\/api\/assets\/([^/]+)\/adjustments$/);
  if (adjustmentsMatch) {
    return json({
      asset_id: adjustmentsMatch[1],
      adjustments: defaultAdjustments(),
      version: 1,
      updated_at: null,
      is_default: true,
    });
  }
  const adjustedPreviewMatch = url.pathname.match(/^\/api\/assets\/([^/]+)\/adjusted-preview$/);
  if (adjustedPreviewMatch) {
    if (request.method() === "POST") {
      return json({
        asset_id: adjustedPreviewMatch[1],
        status: "ready",
        artifact_type: "adjusted_full_preview",
        generation_method: "adjusted_preview_16bit_v1",
        cached: false,
      });
    }
    return route.fulfill({
      status: 200,
      headers: { ...corsHeaders(), "content-type": "image/svg+xml" },
      body: thumbnailSvg(),
    });
  }
  if (url.pathname === "/api/assets") {
    state.assetUrls.push(url.toString());
    const folder = url.searchParams.get("folder_path") || "";
    const items = visibleAssetsForFolder(folder);
    return json({ items, total: items.length, page: 1, page_size: 120, next_cursor: null });
  }
  if (url.pathname.endsWith("/thumbnail") || url.pathname.endsWith("/preview") || /^\/api\/videos\/[^/]+\/(keyframe|proxy)$/.test(url.pathname)) {
    return route.fulfill({
      status: 200,
      headers: { ...corsHeaders(), "content-type": "image/svg+xml" },
      body: thumbnailSvg(),
    });
  }
  if (url.pathname === "/api/jobs/job_1/pause") {
    state.pauseCalls += 1;
    state.jobStatus = "paused";
    return json(mockJob("paused"));
  }
  if (url.pathname === "/api/jobs/job_1/resume") {
    state.resumeCalls += 1;
    state.jobStatus = "running";
    return json(mockJob("running"));
  }
  if (url.pathname === "/api/video-luts/status") {
    return json({ configured: true, rules: 1, lut_files: 1, directory: "mock", luts: [{ file: "mock.cube", name: "Mock LUT", vendor: "Test" }] });
  }
  if (url.pathname === "/api/videos/vid_1/shots") {
    return json({
      asset_id: "vid_1",
      shots: [
        {
          shot_index: 0,
          segment_index: 0,
          segment_type: "video_keyframe",
          start_ms: 5000,
          end_ms: 15000,
          keyframes: [
            {
              segment_id: "seg_1",
              keyframe_ms: 7000,
              embedding_status: "indexed",
              artifact_status: "ready",
            },
          ],
        },
      ],
    });
  }
  if (url.pathname === "/api/videos/vid_1/lut") {
    state.lutSaveCalls += 1;
    return json({ ...allAssets[3], metadata: { manual_lut_file: "mock.cube" } });
  }
  if (url.pathname === "/api/storage/summary") {
    state.storageSummaryCalls += 1;
    return json(storageSummary(state));
  }
  if (url.pathname === "/api/storage/health") {
    state.storageHealthCalls += 1;
    return json(storageHealth(state));
  }
  if (url.pathname === "/api/diagnostics") {
    return json(diagnosticReport());
  }
  if (url.pathname === "/api/storage/cleanup/plan") {
    state.cleanupPlanCalls += 1;
    return json(cleanupPlan("pending"));
  }
  if (url.pathname === "/api/storage/cleanup/execute") {
    state.cleanupExecuteCalls += 1;
    return json(cleanupPlan("completed"));
  }
  if (url.pathname === "/api/videos/vid_1/stream") {
    return route.fulfill({ status: 204, headers: corsHeaders() });
  }
  return route.fallback();
}

function defaultAdjustments() {
  const curve = [
    { x: 0, y: 0 },
    { x: 32768, y: 32768 },
    { x: 65535, y: 65535 },
  ];
  return {
    temperature: 0,
    tint: 0,
    exposure: 0,
    contrast: 0,
    saturation: 0,
    curves: {
      luma: curve,
      r: curve,
      g: curve,
      b: curve,
    },
  };
}
