export type StorageHealth = {
  root_id?: string | null;
  folder_path: string;
  assets: number;
  images: number;
  missing_files: number;
  failed_assets: number;
  thumbnails: number;
  missing_thumbnails: number;
  thumbnail_raw_embedded: number;
  thumbnail_raw_decoded: number;
  full_previews: number;
  embeddings: number;
  missing_embeddings: number;
  missing_vectors: number;
  orphan_temp_video_proxy_folders?: number;
  orphan_temp_video_proxy_bytes?: number;
  legacy_video_proxy_files?: number;
  legacy_video_proxy_bytes?: number;
  model_id: string;
  qdrant_collection: string;
};

export type StorageSummary = {
  root_id?: string | null;
  folder_path: string;
  artifacts: {
    thumbnails: {
      files: number;
      bytes: number;
      assets: number;
      last_generated_at?: string | null;
    };
    full_previews: {
      files: number;
      bytes: number;
      assets: number;
      last_generated_at?: string | null;
    };
    adjusted_previews?: {
      files: number;
      bytes: number;
      assets: number;
      last_generated_at?: string | null;
    };
    video_proxies?: {
      files: number;
      bytes: number;
      assets: number;
      last_generated_at?: string | null;
    };
    video_keyframes?: {
      files: number;
      bytes: number;
      assets: number;
      last_generated_at?: string | null;
    };
  };
  embeddings: {
    points: number;
    assets: number;
    last_generated_at?: string | null;
  };
  scan_jobs: {
    historical: number;
  };
};

export type StorageReconcile = {
  sqlite_embeddings: Array<{
    qdrant_collection: string;
    status: string;
    count: number;
  }>;
  qdrant_collections: string[];
  qdrant_collection_counts: Record<string, number | null>;
  qdrant_collection_errors: Record<string, string>;
  qdrant_list_error: string | null;
  orphan_collections: string[];
  orphan_point_estimates: Record<string, number>;
  verify_vectors: boolean;
  checked_points: number;
  missing_points: number;
  missing_point_samples: string[];
};

export type StorageMaintenance = {
  job_history: {
    kept_recent_jobs: number;
    compacted_jobs: number;
    deleted_old_items: number;
    deleted_terminal_pending_items: number;
  };
  deleted_temp_video_proxy_folders: number;
  legacy_video_proxies: {
    deleted_files: number;
    deleted_bytes: number;
  };
  image_cluster_results: {
    deleted_files: number;
    deleted_bytes: number;
  };
  wal_checkpoint: Array<{
    busy: number;
    log: number;
    checkpointed: number;
  }> | null;
  vacuum: boolean;
  database: {
    db_bytes: number;
    wal_bytes: number;
    shm_bytes: number;
    page_count: number;
    freelist_count: number;
    page_size: number;
    estimated_pages_bytes: number;
    free_pages_bytes: number;
  };
};

export type CleanupPlan = {
  plan_id: string;
  plan_hash: string;
  status: string;
  root_id?: string | null;
  folder_path?: string | null;
  types: string[];
  expires_at: string;
  matched_assets: number;
  artifact_files: number;
  artifact_bytes: number;
  embedding_points: number;
  scan_jobs: number;
  will_delete_original_media: boolean;
  error_message?: string | null;
  audit_id?: string;
  failures?: Array<Record<string, unknown>>;
  matched_types?: CleanupPlanTypeBreakdown[];
  matched_groups?: CleanupPlanGroup[];
  sample_paths?: string[];
  safety_notes?: string[];
};

export type CleanupPlanTypeBreakdown = {
  type: string;
  label?: string;
  items: number;
  bytes: number;
};

export type CleanupPlanGroup = {
  type: string;
  type_label?: string;
  item_id?: string;
  kind?: string;
  model_name?: string;
  model_id?: string;
  parameter_count?: number | null;
  root_id?: string | null;
  root_name?: string | null;
  root_status?: string | null;
  root_path?: string | null;
  asset_path?: string | null;
  folder_path?: string;
  folder_exists?: boolean | null;
  collection?: string;
  exists?: boolean;
  selectable?: boolean;
  selected?: boolean;
  delete_paths?: string[];
  cache_files?: number;
  cache_links?: number;
  cache_file_samples?: Array<{ path: string; bytes?: number; kind?: string }>;
  items: number;
  bytes: number;
  sample_asset_paths?: string[];
  sample_artifact_paths?: string[];
};

export type SevenZipStatus = {
  available: boolean;
  path?: string | null;
  source: string;
  version?: string | null;
  error?: string | null;
};

export type ArchivePackageContent = {
  category: string;
  label: string;
  files: number;
  bytes: number;
  points?: number | null;
};

export type ArchivePackagePlan = {
  plan_id: string;
  plan_hash: string;
  status: string;
  package_name: string;
  package_path: string;
  report_path?: string | null;
  created_at: string;
  expires_at: string;
  encrypted: boolean;
  encryption_mode: string;
  compression: string;
  estimated_bytes: number;
  contents: ArchivePackageContent[];
  readiness: Record<string, unknown>;
  sevenzip: SevenZipStatus;
  warnings: string[];
  errors: string[];
  can_execute: boolean;
  error_message?: string | null;
};

export type ArchivePackageRestorePreflight = {
  status: DiagnosticStatus;
  package_path: string;
  readable: boolean;
  encrypted: boolean;
  encryption_mode: string;
  compatible: boolean;
  summary: Record<string, unknown>;
  manifest?: Record<string, unknown> | null;
  errors: string[];
  warnings: string[];
  sevenzip: SevenZipStatus;
};

export type DiagnosticStatus = "ok" | "warning" | "error" | "unknown";

export type DiagnosticCheck = {
  id: string;
  category: string;
  label: string;
  status: DiagnosticStatus;
  summary: string;
  details: Record<string, unknown>;
  evidence: string[];
};

export type DiagnosticAction = {
  action_id: string;
  label: string;
  destructive: boolean;
  summary: string;
  enabled: boolean;
};

export type DiagnosticReport = {
  generated_at: string;
  overall_status: DiagnosticStatus;
  checks: DiagnosticCheck[];
  actions: DiagnosticAction[];
  report_path?: string | null;
};

export type DiagnosticActionPlan = {
  plan_id: string;
  plan_hash: string;
  action_id: string;
  destructive: boolean;
  summary: string;
  matched_items: number;
  matched_bytes: number;
  expires_at: string;
  matched_types?: CleanupPlanTypeBreakdown[];
  matched_groups?: CleanupPlanGroup[];
  sample_paths?: string[];
  safety_notes?: string[];
  will_delete_original_media?: boolean;
  status?: string;
  result?: Record<string, unknown>;
  error_message?: string | null;
};

export type DiagnosticReportSaveResult = {
  report_name: string;
  report_path: string;
  created_at: string;
};
