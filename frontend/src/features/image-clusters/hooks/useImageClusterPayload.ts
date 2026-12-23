import type {
  ImageClusterCreatePayload,
  ImageClusterJob,
  ImageClusterLargeScopePolicy,
  ImageClusterMissingVectorPolicy,
  ImageClusterResult,
} from "../models";
import type { Asset } from "../../../types";

export type ViewMode = "browse" | "search";

export type ImageClusterScopeQueryParams = {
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
};

export const LARGE_SCOPE_CONFIRMATION_LIMIT = 3000;

export type EffectiveClusterPolicies = {
  missing_vector_policy?: Exclude<ImageClusterMissingVectorPolicy, "generate" | "cancel">;
  large_scope_policy?: Exclude<ImageClusterLargeScopePolicy, "cancel">;
};

export type ResolvedClusterPolicies = {
  missing_vector_policy: Exclude<ImageClusterMissingVectorPolicy, "generate" | "cancel">;
  large_scope_policy: Exclude<ImageClusterLargeScopePolicy, "cancel">;
};

export const DEFAULT_CLUSTER_POLICIES: ResolvedClusterPolicies = {
  missing_vector_policy: "skip",
  large_scope_policy: "degraded",
};

export function clusterPayloadBase(
  params: ImageClusterScopeQueryParams,
): Omit<ImageClusterCreatePayload, "root_id" | "asset_ids" | "tightness"> {
  return {
    folder_path: params.folder_path || undefined,
    media_types: params.media_types,
    tag: params.tag || undefined,
    camera_model_include: params.camera_model_include,
    camera_model_exclude: params.camera_model_exclude,
    lens_model_include: params.lens_model_include,
    lens_model_exclude: params.lens_model_exclude,
    file_format_include: params.file_format_include,
    file_format_exclude: params.file_format_exclude,
    shot_year_include: params.shot_year_include,
    shot_year_exclude: params.shot_year_exclude,
    shot_month_include: params.shot_month_include,
    shot_month_exclude: params.shot_month_exclude,
    shot_day_include: params.shot_day_include,
    shot_day_exclude: params.shot_day_exclude,
    saved_view_id: params.saved_view_id || undefined,
    quick_view_id: params.quick_view_id || undefined,
  };
}

export function resolveClusterPolicies(policies: EffectiveClusterPolicies): ResolvedClusterPolicies {
  return {
    missing_vector_policy: policies.missing_vector_policy || DEFAULT_CLUSTER_POLICIES.missing_vector_policy,
    large_scope_policy: policies.large_scope_policy || DEFAULT_CLUSTER_POLICIES.large_scope_policy,
  };
}

export function estimateCandidateImageCount(viewMode: ViewMode, visibleAssets: Asset[], totalAssets: number) {
  if (viewMode === "search") {
    return visibleAssets.filter((asset) => asset.media_type === "image").length;
  }
  return Math.max(0, totalAssets || visibleAssets.filter((asset) => asset.media_type === "image").length);
}

export function estimateMissingVectorCount(result: ImageClusterResult | null, job: ImageClusterJob | null, visibleAssets: Asset[]) {
  const featureMissing = result?.feature_availability
    ?.filter((feature) => feature.feature_id === "openclip" || feature.feature_id === "dinov2")
    .reduce((max, feature) => Math.max(max, feature.missing_images || 0), 0);
  const visibleMissing = visibleAssets.filter((asset) => asset.media_type === "image" && asset.embedding_status !== "indexed").length;
  return Math.max(featureMissing || 0, result?.missing_vectors || 0, job?.missing_vectors || 0, visibleMissing);
}
