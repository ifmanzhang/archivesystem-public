import type {
  CleanupPlan,
  DiagnosticActionPlan,
  DiagnosticReport,
  StorageHealth,
  StorageSummary,
} from "../models";

export function makeStorageSummary(overrides: Partial<StorageSummary> = {}): StorageSummary {
  return {
    root_id: "root-1",
    folder_path: "Day1",
    artifacts: {
      thumbnails: { files: 2, bytes: 200, assets: 2 },
      full_previews: { files: 1, bytes: 1000, assets: 1 },
      video_proxies: { files: 1, bytes: 5000, assets: 1 },
      video_keyframes: { files: 3, bytes: 300, assets: 1 },
    },
    embeddings: { points: 2, assets: 2 },
    scan_jobs: { historical: 1 },
    ...overrides,
  };
}

export function makeStorageHealth(overrides: Partial<StorageHealth> = {}): StorageHealth {
  return {
    root_id: "root-1",
    folder_path: "Day1",
    assets: 2,
    images: 2,
    missing_files: 0,
    failed_assets: 0,
    thumbnails: 2,
    missing_thumbnails: 0,
    thumbnail_raw_embedded: 0,
    thumbnail_raw_decoded: 0,
    full_previews: 1,
    embeddings: 2,
    missing_embeddings: 0,
    missing_vectors: 0,
    model_id: "model",
    qdrant_collection: "archive",
    ...overrides,
  };
}

export function makeCleanupPlan(overrides: Partial<CleanupPlan> = {}): CleanupPlan {
  return {
    plan_id: "plan-1",
    plan_hash: "hash",
    status: "pending",
    root_id: "root-1",
    folder_path: "Day1",
    types: ["thumbnails"],
    expires_at: "2026-01-01 01:00:00",
    matched_assets: 2,
    artifact_files: 2,
    artifact_bytes: 200,
    embedding_points: 0,
    scan_jobs: 0,
    will_delete_original_media: false,
    matched_types: [{ type: "thumbnails", label: "缩略图", items: 2, bytes: 200 }],
    matched_groups: [
      {
        type: "thumbnails",
        type_label: "缩略图",
        root_id: "root-1",
        root_name: "Test Root",
        root_status: "active",
        asset_path: "Day1/image.jpg",
        folder_path: "Day1",
        folder_exists: true,
        items: 2,
        bytes: 200,
        sample_asset_paths: ["Day1/image.jpg"],
        sample_artifact_paths: ["thumbnails/asset_asset-1.jpg"],
      },
    ],
    safety_notes: ["不会删除原始素材文件。"],
    ...overrides,
  };
}

export function makeDiagnosticReport(overrides: Partial<DiagnosticReport> = {}): DiagnosticReport {
  return {
    generated_at: "2026-01-01 00:00:00",
    overall_status: "warning",
    checks: [
      {
        id: "backend.status",
        category: "Backend/API",
        label: "API 与运行配置",
        status: "ok",
        summary: "后端已解锁。",
        details: {},
        evidence: ["unlocked=true"],
      },
      {
        id: "qdrant.collections",
        category: "Qdrant",
        label: "collection 与 SQLite 引用",
        status: "warning",
        summary: "存在孤儿 collection。",
        details: {},
        evidence: ["orphan_collections=1"],
      },
    ],
    actions: [
      {
        action_id: "delete_orphan_qdrant_collections",
        label: "删除孤儿 Qdrant collection",
        destructive: true,
        summary: "删除 SQLite 未引用的 collection。",
        enabled: true,
      },
    ],
    ...overrides,
  };
}

export function makeDiagnosticPlan(overrides: Partial<DiagnosticActionPlan> = {}): DiagnosticActionPlan {
  return {
    plan_id: "diag-plan-1",
    plan_hash: "abcdef1234567890",
    action_id: "delete_orphan_qdrant_collections",
    destructive: true,
    summary: "将删除 1 个孤儿 collection。",
    matched_items: 1,
    matched_bytes: 0,
    expires_at: "2026-01-01 01:00:00",
    status: "pending",
    matched_types: [{ type: "qdrant_collections", label: "孤儿 Qdrant collection", items: 1, bytes: 0 }],
    matched_groups: [
      {
        type: "qdrant_collection",
        type_label: "孤儿 Qdrant collection",
        collection: "orphan_collection",
        folder_path: "",
        items: 1,
        bytes: 0,
        sample_artifact_paths: ["orphan_collection"],
      },
    ],
    safety_notes: ["不会删除原始素材文件。"],
    ...overrides,
  };
}
