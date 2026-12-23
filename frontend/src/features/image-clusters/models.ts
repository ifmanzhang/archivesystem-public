import type { Asset, BulkActionFailure, BulkTagMode } from "../../types";

export type ImageClusterTightness = "strict" | "standard" | "loose";
export type ImageClusterAlgorithmMode = "exact" | "approx";
export type ImageClusterSimilarityPreset =
  | "balanced_visual"
  | "near_duplicate"
  | "semantic"
  | "color_mood"
  | "time_place";
export type ImageClusterMissingVectorPolicy = "generate" | "skip" | "cancel";
export type ImageClusterLargeScopePolicy = "degraded" | "full" | "cancel";
export type ImageClusterWeightSource = "preset" | "custom";
export type ImageClusterGroupStatus = "active" | "ignored" | "fixed" | "saved" | "reviewed" | "superseded";
export type ImageClusterDecision =
  | "ignore"
  | "unignore"
  | "fix"
  | "unfix"
  | "save_collection"
  | "review"
  | "unreview"
  | "tag_append"
  | "tag_replace"
  | "tag_remove"
  | "cannot_link"
  | "must_link";
export type ImageClusterRefreshMode = "incremental" | "full";

export type ImageClusterSimilarityWeights = {
  openclip?: number;
  dinov2?: number;
  color?: number;
  near_duplicate_hash?: number;
  composition_edges?: number;
  crop_local?: number;
  texture?: number;
  exif_time_device?: number;
};

export type ImageClusterSimilarityProfile = {
  preset: ImageClusterSimilarityPreset;
  preset_label: string;
  weights: Required<ImageClusterSimilarityWeights>;
  weight_source: ImageClusterWeightSource;
  active_features: string[];
};

export type ImageClusterFeatureAvailability = {
  feature_id: string;
  label: string;
  available: boolean;
  reason: string | null;
  available_images: number | null;
  missing_images: number | null;
};

export type ImageClusterWeightedSimilaritySummary = {
  active_weight_total: number;
  normalized_weights: Record<string, number>;
  note: string | null;
};

export type ImageClusterCreatePayload = {
  root_id: string;
  folder_path?: string | null;
  media_types?: string[];
  tag?: string | null;
  camera_model_include?: string[];
  camera_model_exclude?: string[];
  lens_model_include?: string[];
  lens_model_exclude?: string[];
  file_format_include?: string[];
  file_format_exclude?: string[];
  shot_year_include?: string[];
  shot_year_exclude?: string[];
  shot_month_include?: string[];
  shot_month_exclude?: string[];
  shot_day_include?: string[];
  shot_day_exclude?: string[];
  saved_view_id?: string | null;
  quick_view_id?: string | null;
  asset_ids?: string[];
  tightness?: ImageClusterTightness;
  similarity_preset?: ImageClusterSimilarityPreset;
  similarity_weights?: ImageClusterSimilarityWeights | null;
  missing_vector_policy?: ImageClusterMissingVectorPolicy;
  large_scope_policy?: ImageClusterLargeScopePolicy;
};

export type ImageClusterJob = {
  job_id: string;
  root_id: string;
  status: string;
  scan_phase: string;
  run_id: string | null;
  tightness: ImageClusterTightness;
  similarity_profile: ImageClusterSimilarityProfile | null;
  algorithm_mode: ImageClusterAlgorithmMode | null;
  result_ready: boolean;
  result_path: string | null;
  total_images: number | null;
  vector_images: number | null;
  missing_vectors: number | null;
  clustered_images: number | null;
  singleton_images: number | null;
  cluster_count: number | null;
  error_message: string | null;
  progress: Record<string, unknown> | null;
};

export type ImageClusterNode = {
  asset: Asset;
  role: "representative" | "member" | "singleton";
  similarity_to_representative: number | null;
};

export type ImageClusterEdge = {
  source_asset_id: string;
  target_asset_id: string;
  similarity: number;
};

export type ImageClusterMapLayout = {
  method: string;
  random_seed: number | null;
  coordinate_space: string;
  point_count: number;
};

export type ImageClusterMapNode = {
  asset_id: string;
  cluster_id: string | null;
  role: "representative" | "member" | "singleton";
  asset: Asset | null;
  x: number;
  y: number;
  z: number;
  similarity_to_representative: number | null;
};

export type ImageClusterMapEdge = {
  cluster_id: string | null;
  source_asset_id: string;
  target_asset_id: string;
  similarity: number;
};

export type ImageClusterGroup = {
  cluster_id: string;
  group_id: string | null;
  canonical_group_id: string | null;
  label: string;
  status: ImageClusterGroupStatus | null;
  reviewed: boolean | null;
  collection_id: string | null;
  size: number;
  average_similarity: number | null;
  max_similarity: number | null;
  representative_asset_id: string | null;
  preview_nodes: ImageClusterNode[];
  preview_edges: ImageClusterEdge[];
  edge_count: number;
};

export type ImageClusterResult = {
  job: ImageClusterJob;
  run_id: string | null;
  generated_at: string | null;
  scope_label: string | null;
  scope_hash: string | null;
  model_id: string | null;
  qdrant_collection: string | null;
  tightness: ImageClusterTightness;
  similarity_profile: ImageClusterSimilarityProfile | null;
  feature_availability: ImageClusterFeatureAvailability[];
  weighted_similarity_summary: ImageClusterWeightedSimilaritySummary | null;
  missing_vector_policy: ImageClusterMissingVectorPolicy | null;
  large_scope_policy: ImageClusterLargeScopePolicy | null;
  algorithm_mode: ImageClusterAlgorithmMode | null;
  stale: boolean | null;
  total_images: number;
  vector_images: number;
  missing_vectors: number;
  clustered_images: number;
  singleton_images: number;
  cluster_count: number;
  warnings: string[];
  map_layout: ImageClusterMapLayout | null;
  map_nodes: ImageClusterMapNode[];
  map_edges: ImageClusterMapEdge[];
  clusters: ImageClusterGroup[];
  singletons: {
    count: number;
    preview_nodes: ImageClusterNode[];
  };
};

export type ImageClusterGroupPage = {
  job_id: string;
  cluster_id: string;
  page: number;
  page_size: number;
  total: number;
  nodes: ImageClusterNode[];
  edges: ImageClusterEdge[];
};

export type ImageClusterRun = {
  run_id: string;
  job_id: string | null;
  root_id: string;
  scope_hash: string;
  scope_label: string;
  settings_hash: string;
  model_id: string;
  qdrant_collection: string;
  tightness: ImageClusterTightness | string;
  similarity_preset: ImageClusterSimilarityPreset | string;
  similarity_weights: Record<string, number>;
  algorithm_mode: string | null;
  status: string;
  generated_at: string;
  created_at: string | null;
  updated_at: string | null;
  summary: Record<string, unknown>;
  warnings: string[];
  status_counts: Record<string, number>;
};

export type ImageClusterRunGroups = {
  run: ImageClusterRun;
  page: number;
  page_size: number;
  total: number;
  items: ImageClusterGroup[];
};

export type ImageClusterDecisionResponse = {
  decision_id: string | null;
  run_id: string;
  group_id: string | null;
  decision: ImageClusterDecision | string;
  group: ImageClusterGroup | null;
  target_type: string | null;
  target_key: string | null;
};

export type ImageClusterActionBatch = {
  batch_id: string | null;
  run_id: string;
  action: string;
  status: "completed" | "partial" | "failed" | string;
  updated_count: number;
  added_count: number;
  skipped_count: number;
  failed: BulkActionFailure[];
  result: Record<string, unknown>;
};

export type ImageClusterExplanationFeature = {
  feature_id: string;
  label: string;
  weight: number;
  raw_score: number | null;
  normalized_weight: number;
  contribution: number;
  available: boolean;
};

export type ImageClusterEdgeExplanation = {
  source_asset_id: string;
  target_asset_id: string;
  similarity: number;
  features: ImageClusterExplanationFeature[];
  missing_features: string[];
  summary: string | null;
  caveats: string[];
};

export type ImageClusterExplanation = {
  run_id: string;
  group_id: string;
  representative_asset_id: string | null;
  summary: string;
  edges: Array<{
    source_asset_id: string;
    target_asset_id: string;
    similarity: number;
    explanation: ImageClusterEdgeExplanation;
  }>;
  warnings: string[];
};

export type ImageClusterRefreshResponse = {
  run_id: string;
  mode: ImageClusterRefreshMode;
  requires_full_rerun: boolean;
  message: string;
};

export type ImageClusterSaveCollectionPayload = {
  mode: "create" | "existing";
  collection_name?: string | null;
  collection_id?: string | null;
  asset_ids?: string[] | null;
};

export type ImageClusterTagGroupPayload = {
  mode: BulkTagMode;
  tags: string[];
  asset_ids?: string[] | null;
};
