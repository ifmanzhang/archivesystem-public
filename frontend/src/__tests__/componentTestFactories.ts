import type {
  Asset,
  CopyJob,
  ImportPreflightPlan,
  LibraryRoot,
  MetadataFacets,
} from "../types";
import type { CanonicalJob } from "../features/jobs";
import type { NativePlayerStatus } from "../runtime";

export function makeAsset(overrides: Partial<Asset> = {}): Asset {
  return {
    asset_id: "asset-1",
    root_id: "root-1",
    root_name: "Test Root",
    relative_path: "Day1/image.jpg",
    size_bytes: 1024,
    mtime_ns: 1,
    file_format: "jpg",
    media_type: "image",
    scan_status: "ok",
    file_status: "online",
    embedding_status: "indexed",
    updated_at: "2026-01-01 00:00:00",
    ...overrides,
  };
}

export function makeCanonicalJob(overrides: Partial<CanonicalJob> = {}): CanonicalJob {
  return {
    job_id: "job-1",
    root_id: "root-1",
    job_kind: "scan",
    status: "running",
    phase: "processing",
    asset_id: null,
    folder_path: null,
    scope_json: null,
    options_json: null,
    total_items: 10,
    processed_items: 2,
    success_items: 2,
    skipped_items: 0,
    failed_items: 0,
    progress_json: null,
    retry_of_job_id: null,
    attempt_index: 1,
    retry_policy_json: null,
    error_code: null,
    error_message: null,
    failure_category: null,
    severity: null,
    retryable: 0,
    requires_user_action: 0,
    report_path: null,
    result_path: null,
    created_at: "2026-01-01 00:00:00",
    queued_at: "2026-01-01 00:00:00",
    started_at: "2026-01-01 00:00:01",
    paused_at: null,
    finished_at: null,
    last_heartbeat_at: "2026-01-01 00:00:01",
    ...overrides,
  };
}

export function makeCopyJob(overrides: Partial<CopyJob> = {}): CopyJob {
  return {
    job_id: "copy-1",
    status: "running",
    source_root_path: "C:\\source",
    source_root_label: "source",
    destination_root_path: "D:\\dest",
    destination_root_label: "dest",
    algorithm: "xxhash64",
    copy_concurrency: 1,
    verify_concurrency: 1,
    total_files: 3,
    total_bytes: 300,
    processed_files: 1,
    verified_files: 1,
    conflict_files: 0,
    skipped_files: 0,
    failed_files: 0,
    critical_failures: 0,
    copied_bytes: 100,
    created_at: "2026-01-01 00:00:00",
    started_at: "2026-01-01 00:00:01",
    finished_at: null,
    items: [],
    ...overrides,
  };
}

export function makeRoot(overrides: Partial<LibraryRoot> = {}): LibraryRoot {
  return {
    root_id: "root-1",
    display_name: "Test Root",
    root_path: "C:\\library",
    sidecar_path: "C:\\library\\.archive",
    status: "online",
    created_at: "2026-01-01 00:00:00",
    ...overrides,
  };
}

export function makeMetadataFacets(): MetadataFacets {
  return {
    camera_makes: [{ value: "Sony", count: 2 }],
    camera_models: [{ value: "Sony A7", count: 2 }],
    lens_models: [{ value: "FE 35mm", count: 1 }],
    file_formats: [{ value: "jpg", count: 2 }],
    scan_statuses: [{ value: "ok", count: 2 }],
    shot_years: [{ value: "2026", count: 2 }],
    shot_months: [{ value: "2026-01", count: 2 }],
    shot_days: [{ value: "2026-01-01", count: 2 }],
  };
}

export function makeImportPreflightPlan(overrides: Partial<ImportPreflightPlan> = {}): ImportPreflightPlan {
  return {
    plan_id: "import-plan-1",
    plan_hash: "hash",
    status: "pending",
    root_path: "C:\\incoming",
    target_root_id: null,
    target_root_path: null,
    media_types: ["image"],
    include_jpegs: false,
    dedupe_strategy: "fast",
    expires_at: "2026-01-01 01:00:00",
    created_at: "2026-01-01 00:00:00",
    totals: {
      total_items: 7,
      total_bytes: 700,
      new_items: 2,
      new_bytes: 200,
      changed_items: 1,
      changed_bytes: 100,
      existing_items: 1,
      existing_bytes: 100,
      duplicate_items: 1,
      duplicate_bytes: 100,
      skipped_items: 2,
      skipped_bytes: 200,
    },
    groups: [
      {
        category: "new",
        label: "新增",
        items: 2,
        bytes: 200,
        will_import: true,
        requires_decision: false,
        samples: [
          {
            item_id: "new-1",
            category: "new",
            source_relative_path: "Day1/new.png",
            target_relative_path: "Day1/new.png",
            absolute_path: "C:\\incoming\\Day1\\new.png",
            file_name: "new.png",
            size_bytes: 200,
            media_type: "image",
            file_format: "png",
            reason: "未在库中发现匹配素材",
          },
        ],
      },
      {
        category: "changed",
        label: "需更新",
        items: 1,
        bytes: 100,
        will_import: false,
        requires_decision: true,
        samples: [
          {
            item_id: "changed-1",
            category: "changed",
            source_relative_path: "Day1/changed.png",
            target_relative_path: "Day1/changed.png",
            absolute_path: "C:\\incoming\\Day1\\changed.png",
            file_name: "changed.png",
            size_bytes: 100,
            media_type: "image",
            file_format: "png",
            reason: "同一路径文件已变化",
            match_root_name: "Library",
            match_relative_path: "Day1/changed.png",
          },
        ],
      },
      { category: "existing", label: "已在库", items: 1, bytes: 100, will_import: false, requires_decision: false, samples: [] },
      { category: "duplicate", label: "重复", items: 1, bytes: 100, will_import: false, requires_decision: false, samples: [] },
      { category: "skipped", label: "跳过", items: 2, bytes: 200, will_import: false, requires_decision: false, samples: [] },
    ],
    can_execute: true,
    ...overrides,
  };
}

export function makeNativeStatus(overrides: Partial<NativePlayerStatus> = {}): NativePlayerStatus {
  return {
    available: true,
    playing: false,
    asset_id: "asset-1",
    time_pos_ms: 5000,
    duration_ms: 10000,
    codec: "h264",
    resolution: "1920x1080",
    bit_depth: "10",
    chroma_format: "yuv420p10le",
    decode_path: "native",
    renderer: "mpv",
    dropped_frames: 0,
    hwdec: "auto",
    volume: 80,
    muted: false,
    lut_enabled: true,
    lut_available: true,
    lut_name: "Mock LUT",
    lut_path_status: "matched",
    filter_path: "gpu",
    error: null,
    ...overrides,
  };
}
