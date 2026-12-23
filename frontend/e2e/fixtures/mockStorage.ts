import type { MockState } from "./mockState";

export function cleanupPlan(statusValue: "pending" | "completed") {
  return {
    plan_id: "plan_1",
    plan_hash: "hash_1",
    status: statusValue,
    root_id: null,
    folder_path: "",
    types: ["thumbnails"],
    matched_assets: 2,
    artifact_files: 2,
    artifact_bytes: 2000,
    embedding_points: 0,
    scan_jobs: 0,
    will_delete_original_media: false,
    expires_at: "2026-01-01 01:00:00",
  };
}

export function storageSummary(state: MockState) {
  const largeVideoProxyBytes = 11 * 1024 * 1024 * 1024;
  return {
    root_id: null,
    folder_path: "",
    artifacts: {
      thumbnails: { files: state.cleanupExecuteCalls ? 0 : 2, bytes: state.cleanupExecuteCalls ? 0 : 2000 },
      full_previews: { files: 1, bytes: 3000 },
      video_proxies: { files: state.cleanupExecuteCalls ? 0 : 1, bytes: state.largeVideoProxyCache && !state.cleanupExecuteCalls ? largeVideoProxyBytes : 4000 },
      video_keyframes: { files: 1, bytes: 1000 },
    },
    embeddings: { points: state.cleanupExecuteCalls ? 0 : 3 },
    scan_jobs: { historical: 4 },
  };
}

export function storageHealth(state: MockState) {
  return {
    folder_path: "",
    assets: 4,
    images: 3,
    missing_files: 0,
    failed_assets: 0,
    thumbnails: state.cleanupExecuteCalls ? 0 : 3,
    missing_thumbnails: state.cleanupExecuteCalls ? 3 : 0,
    thumbnail_raw_embedded: 1,
    thumbnail_raw_decoded: 1,
    full_previews: 1,
    embeddings: state.cleanupExecuteCalls ? 0 : 3,
    missing_embeddings: state.cleanupExecuteCalls ? 3 : 0,
    missing_vectors: 0,
    orphan_temp_video_proxy_folders: state.largeVideoProxyCache && !state.cleanupExecuteCalls ? 1 : 0,
    orphan_temp_video_proxy_bytes: state.largeVideoProxyCache && !state.cleanupExecuteCalls ? 512 * 1024 * 1024 : 0,
    legacy_video_proxy_files: 0,
    legacy_video_proxy_bytes: 0,
    model_id: "test_model",
    qdrant_collection: "test_collection",
  };
}

export function diagnosticReport() {
  return {
    generated_at: "2026-01-01 00:00:00",
    overall_status: "ok",
    checks: [
      {
        id: "backend.status",
        category: "Backend/API",
        label: "API",
        status: "ok",
        summary: "ok",
        details: {},
        evidence: ["mock"],
      },
    ],
    actions: [],
  };
}
