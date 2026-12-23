export type Status = {
  unlocked: boolean;
  encrypted: boolean;
  qdrant_collection: string;
  model_id: string;
  embedding_backend?: string;
  openclip_worker_process?: boolean;
  embedding_dim?: number;
  compute?: {
    torch_available: boolean;
    torch_version?: string;
    cuda_available: boolean;
    cuda_version?: string;
    device_count?: number;
    device: string;
    device_name?: string;
    error?: string;
  };
  bind_host: string;
};

export type LibraryRoot = {
  root_id: string;
  display_name: string;
  root_path: string;
  sidecar_path: string;
  status: string;
  previous_root_path?: string | null;
  last_seen_at?: string | null;
  offline_since?: string | null;
  created_at: string;
};

export type DirectoryTreeNode = {
  name: string;
  path: string;
  asset_count: number;
  children: DirectoryTreeNode[];
};

export type LibraryRootTree = LibraryRoot & {
  asset_count: number;
  file_status_counts?: Record<string, number>;
  tree: DirectoryTreeNode;
};

export type Asset = {
  asset_id: string;
  root_id: string;
  root_name: string;
  relative_path: string;
  size_bytes: number;
  mtime_ns: number;
  file_format: string;
  media_type: string;
  is_raw?: boolean;
  camera_make?: string | null;
  camera_model?: string | null;
  lens_model?: string | null;
  shot_at?: string | null;
  scan_status: string;
  scan_error?: string | null;
  file_status?: "online" | "missing" | "needs_verify" | "relinked";
  thumbnail_status?: "ready" | "missing" | string | null;
  embedding_status?: "indexed" | "missing";
  embedding_model_id?: string | null;
  updated_at: string;
  score?: number;
  segment_id?: string;
  segment_type?: string;
  segment_label?: string;
  shot_index?: number;
  start_ms?: number;
  end_ms?: number;
  keyframe_ms?: number;
  model_id?: string;
  tags?: string[];
  metadata?: Record<string, string>;
  segments?: Array<Record<string, unknown>>;
};

export type AssetPage = {
  items: Asset[];
  total: number;
  page: number;
  page_size: number;
  next_cursor?: string | null;
};

export type BulkTagMode = "append" | "replace" | "remove";

export type BulkActionFailure = {
  asset_id?: string | null;
  group_id?: string | null;
  error: string;
};

export type BulkTagsResponse = {
  updated_count: number;
  failed: BulkActionFailure[];
};

export type BulkCollectionItemsResponse = {
  collection_id: string;
  added_count: number;
  skipped_count: number;
  failed: BulkActionFailure[];
};

export type CollectionWithItemsResponse = BulkCollectionItemsResponse & {
  collection: CollectionInfo;
};

export type SavedView = {
  saved_view_id: string;
  name: string;
  kind: "saved_search" | "smart_view" | string;
  query_json: Record<string, unknown>;
  sort_by: string;
  sort_dir: "asc" | "desc" | string;
  created_at: string;
  updated_at: string;
};

export type QuickView = {
  quick_view_id: "recent_imports" | "missing_thumbnails" | "missing_exif" | "missing_vectors" | "missing_files" | string;
  name: string;
  description: string;
  sort_by: string;
  sort_dir: "asc" | "desc" | string;
};

export type SavedViewsList = {
  items: SavedView[];
  quick_views: QuickView[];
};

export type ActiveListingView =
  | { type: "saved"; id: string; name: string }
  | { type: "quick"; id: string; name: string }
  | null;

export type AdjustmentCurvePoint = {
  x: number;
  y: number;
};

export type AdjustmentCurves = {
  luma: AdjustmentCurvePoint[];
  r: AdjustmentCurvePoint[];
  g: AdjustmentCurvePoint[];
  b: AdjustmentCurvePoint[];
};

export type AdjustmentBaseline = {
  temperature_kelvin: number;
  tint: number;
  source: string;
  working_domain?: string;
};

export type ImageAdjustments = {
  temperature_kelvin: number;
  tint: number;
  exposure_ev: number;
  contrast: number;
  saturation: number;
  curves: AdjustmentCurves;
};

export type AssetAdjustmentRecord = {
  asset_id: string;
  adjustments: ImageAdjustments;
  baseline?: AdjustmentBaseline;
  working_domain?: string;
  version: number;
  updated_at?: string | null;
  is_default: boolean;
};

export type AdjustmentPreset = {
  preset_id: string;
  name: string;
  adjustments: ImageAdjustments;
  version: number;
  created_at: string;
  updated_at: string;
};

export type AdjustmentBatchItem = {
  asset_id: string;
  status: string;
  reason?: string | null;
};

export type AdjustmentBatchResult = {
  source_asset_id?: string | null;
  source_version?: number | null;
  preset_id?: string | null;
  preset_name?: string | null;
  copied?: number | null;
  applied?: number | null;
  skipped: number;
  results: AdjustmentBatchItem[];
};

export type AdjustmentPresetDeleteResult = {
  preset_id: string;
  deleted: boolean;
  name: string;
};

export type RgbHistogram = {
  bins: number;
  r: number[];
  g: number[];
  b: number[];
  max_count: number;
};

export type AdjustedPreviewResult = {
  asset_id: string;
  status: "ready" | "failed";
  artifact_type?: string | null;
  relative_path?: string;
  size_bytes?: number;
  generation_method?: string | null;
  width?: number | null;
  height?: number | null;
  cached?: boolean;
  error?: string;
  preview_url?: string;
  histogram?: RgbHistogram | null;
  diagnostics?: Record<string, unknown> | null;
};

export type TagInfo = {
  tag: string;
  count: number;
};

export type CollectionInfo = {
  collection_id: string;
  name: string;
  count: number;
  created_at: string;
};

export type DirectoryListing = {
  path: string | null;
  parent: string | null;
  roots: string[];
  directories: Array<{
    name: string;
    path: string;
  }>;
};

export type DirectoryPick = {
  path: string | null;
};

export type ImportPreflightItemSample = {
  item_id: string;
  category: string;
  source_relative_path: string;
  target_relative_path: string;
  absolute_path: string;
  file_name: string;
  size_bytes: number;
  media_type?: string | null;
  file_format?: string | null;
  reason?: string | null;
  match_asset_id?: string | null;
  match_root_id?: string | null;
  match_root_name?: string | null;
  match_relative_path?: string | null;
};

export type ImportPreflightGroup = {
  category: "new" | "changed" | "existing" | "duplicate" | "skipped" | string;
  label: string;
  items: number;
  bytes: number;
  will_import: boolean;
  requires_decision: boolean;
  samples: ImportPreflightItemSample[];
};

export type ImportPreflightPlan = {
  plan_id: string;
  plan_hash: string;
  status: string;
  root_path: string;
  target_root_id?: string | null;
  target_root_path?: string | null;
  media_types: string[];
  include_jpegs: boolean;
  dedupe_strategy: string;
  expires_at: string;
  created_at: string;
  totals: Record<string, number>;
  groups: ImportPreflightGroup[];
  can_execute: boolean;
  error_message?: string | null;
};

export type ImportPreflightExecuteResult = {
  queued: boolean;
  root_id?: string | null;
  job_id?: string | null;
  plan_id: string;
  plan_hash: string;
  status: string;
  imported_files: number;
  skipped_files: number;
  updated_files: number;
  message: string;
};

export type MetadataFacetItem = {
  value: string;
  count: number;
};

export type MetadataFacets = {
  camera_makes: MetadataFacetItem[];
  camera_models: MetadataFacetItem[];
  lens_models: MetadataFacetItem[];
  file_formats: MetadataFacetItem[];
  scan_statuses: MetadataFacetItem[];
  shot_years: MetadataFacetItem[];
  shot_months: MetadataFacetItem[];
  shot_days: MetadataFacetItem[];
};

export type EmbeddingCoverage = {
  model_id: string;
  qdrant_collection: string;
  indexed_images: number;
  total_images: number;
  missing_images: number;
};

export type ThumbnailCoverage = {
  generated_images: number;
  total_images: number;
  missing_images: number;
  coverage_source?: string;
  verified_at?: string | null;
};

export type MetadataCoverage = {
  read_images: number;
  total_images: number;
  missing_images: number;
  coverage_source?: string;
  verified_at?: string | null;
};

export type VideoShot = {
  shot_index: number;
  segment_index?: number;
  segment_type?: string;
  source?: string;
  start_ms?: number | null;
  end_ms?: number | null;
  keyframes: Array<{
    segment_id: string;
    keyframe_ms?: number | null;
    embedding_status: "indexed" | "missing";
    artifact_status: "ready" | "missing";
  }>;
};

export type VideoShotsResponse = {
  asset_id: string;
  shots: VideoShot[];
};

export type VideoLutStatus = {
  configured: boolean;
  rules: number;
  lut_files: number;
  directory: string;
  luts?: Array<{
    file: string;
    name: string;
    vendor?: string;
  }>;
};

export type CopyJobItemStatus =
  | "pending"
  | "copying"
  | "verifying"
  | "verified"
  | "conflict"
  | "source_changed"
  | "hash_mismatch"
  | "read_error"
  | "write_error"
  | "cancelled"
  | "skipped_link"
  | "skipped_unsupported";

export type CopyJobStatus =
  | "created"
  | "running"
  | "pausing"
  | "paused"
  | "cancelling"
  | "cancelled"
  | "completed"
  | "completed_with_errors"
  | "failed";

export type CopyJobItem = {
  item_id: string;
  job_id: string;
  relative_path: string;
  source_root_path?: string | null;
  source_root_label?: string | null;
  source_relative_path?: string | null;
  file_name: string;
  size_bytes: number;
  source_hash?: string | null;
  destination_hash?: string | null;
  status: CopyJobItemStatus;
  error_message?: string | null;
  bytes_copied: number;
  started_at?: string | null;
  finished_at?: string | null;
};

export type CopyJob = {
  job_id: string;
  status: CopyJobStatus;
  source_root_path?: string;
  source_root_label: string;
  source_roots?: { path: string; label: string }[];
  destination_root_path?: string;
  destination_root_label: string;
  destination_roots?: { path: string; label: string }[];
  algorithm: string;
  copy_concurrency: number;
  verify_concurrency: number;
  total_files: number;
  total_bytes: number;
  processed_files: number;
  verified_files: number;
  conflict_files: number;
  skipped_files: number;
  failed_files: number;
  critical_failures: number;
  copied_bytes: number;
  error_message?: string | null;
  report_name?: string | null;
  created_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  items?: CopyJobItem[];
};

export type RelinkCandidate = {
  candidate_id: string;
  root_id: string;
  asset_id: string;
  old_relative_path: string;
  new_relative_path: string;
  match_method: string;
  confidence: string;
  status: string;
  size_bytes: number;
  mtime_ns: number;
  hash_algorithm?: string | null;
  hash_value?: string | null;
  created_at: string;
  resolved_at?: string | null;
  file_format?: string;
  asset_size_bytes?: number;
  root_name?: string;
};
