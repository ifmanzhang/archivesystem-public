import type { Asset, BulkActionFailure } from "../../types";
import type {
  ImageClusterActionBatch,
  ImageClusterAlgorithmMode,
  ImageClusterCreatePayload,
  ImageClusterDecision,
  ImageClusterDecisionResponse,
  ImageClusterEdge,
  ImageClusterEdgeExplanation,
  ImageClusterExplanation,
  ImageClusterExplanationFeature,
  ImageClusterFeatureAvailability,
  ImageClusterGroup,
  ImageClusterGroupPage,
  ImageClusterGroupStatus,
  ImageClusterJob,
  ImageClusterLargeScopePolicy,
  ImageClusterMapEdge,
  ImageClusterMapLayout,
  ImageClusterMapNode,
  ImageClusterMissingVectorPolicy,
  ImageClusterNode,
  ImageClusterRefreshMode,
  ImageClusterRefreshResponse,
  ImageClusterResult,
  ImageClusterRun,
  ImageClusterRunGroups,
  ImageClusterSaveCollectionPayload,
  ImageClusterSimilarityPreset,
  ImageClusterSimilarityProfile,
  ImageClusterSimilarityWeights,
  ImageClusterTagGroupPayload,
  ImageClusterTightness,
  ImageClusterWeightedSimilaritySummary,
  ImageClusterWeightSource,
} from "./models";
import type {
  WireImageClusterBulkAction,
  WireImageClusterBulkDecisionRequest,
  WireImageClusterCreateRequest,
  WireImageClusterDecisionRequest,
  WireImageClusterDecisionResponse,
  WireImageClusterExplanation,
  WireImageClusterGroup,
  WireImageClusterGroupPage,
  WireImageClusterJob,
  WireImageClusterRefreshRequest,
  WireImageClusterRefreshResponse,
  WireImageClusterResult,
  WireImageClusterRun,
  WireImageClusterRunGroups,
  WireImageClusterSaveCollectionRequest,
  WireImageClusterTagGroupRequest,
} from "./wire";

type WireImageClusterNode = WireImageClusterGroup["preview_nodes"][number];
type WireImageClusterEdge = WireImageClusterGroup["preview_edges"][number];
type WireAsset = WireImageClusterNode["asset"];
type WireSimilarityProfile = NonNullable<WireImageClusterJob["similarity_profile"]>;
type WireFeatureAvailability = NonNullable<WireImageClusterResult["feature_availability"]>[number];
type WireWeightedSimilaritySummary = NonNullable<WireImageClusterResult["weighted_similarity_summary"]>;
type WireMapLayout = NonNullable<WireImageClusterResult["map_layout"]>;
type WireMapNode = NonNullable<WireImageClusterResult["map_nodes"]>[number];
type WireMapEdge = NonNullable<WireImageClusterResult["map_edges"]>[number];
type WireExplanationEdge = NonNullable<WireImageClusterExplanation["edges"]>[number];
type WireEdgeExplanation = WireExplanationEdge["explanation"];
type WireExplanationFeature = NonNullable<WireEdgeExplanation["features"]>[number];

const TIGHTNESSES = ["strict", "standard", "loose"] as const;
const ALGORITHM_MODES = ["exact", "approx"] as const;
const SIMILARITY_PRESETS = ["balanced_visual", "near_duplicate", "semantic", "color_mood", "time_place"] as const;
const MISSING_VECTOR_POLICIES = ["generate", "skip", "cancel"] as const;
const LARGE_SCOPE_POLICIES = ["degraded", "full", "cancel"] as const;
const WEIGHT_SOURCES = ["preset", "custom"] as const;
const GROUP_STATUSES = ["active", "ignored", "fixed", "saved", "reviewed", "superseded"] as const;
const NODE_ROLES = ["representative", "member", "singleton"] as const;
const REFRESH_MODES = ["incremental", "full"] as const;
const FILE_STATUSES = ["online", "missing", "needs_verify", "relinked"] as const;
const EMBEDDING_STATUSES = ["indexed", "missing"] as const;

function includesValue<const Values extends readonly string[]>(values: Values, value: unknown): value is Values[number] {
  return typeof value === "string" && values.some((candidate) => candidate === value);
}

function toTightness(value: unknown): ImageClusterTightness | undefined {
  return includesValue(TIGHTNESSES, value) ? value : undefined;
}

function toAlgorithmMode(value: unknown): ImageClusterAlgorithmMode | undefined {
  return includesValue(ALGORITHM_MODES, value) ? value : undefined;
}

function toSimilarityPreset(value: unknown): ImageClusterSimilarityPreset | undefined {
  return includesValue(SIMILARITY_PRESETS, value) ? value : undefined;
}

function toMissingVectorPolicy(value: unknown): ImageClusterMissingVectorPolicy | undefined {
  return includesValue(MISSING_VECTOR_POLICIES, value) ? value : undefined;
}

function toLargeScopePolicy(value: unknown): ImageClusterLargeScopePolicy | undefined {
  return includesValue(LARGE_SCOPE_POLICIES, value) ? value : undefined;
}

function toWeightSource(value: unknown): ImageClusterWeightSource | undefined {
  return includesValue(WEIGHT_SOURCES, value) ? value : undefined;
}

function toGroupStatus(value: unknown): ImageClusterGroupStatus | undefined {
  return includesValue(GROUP_STATUSES, value) ? value : undefined;
}

function toNodeRole(value: unknown): ImageClusterNode["role"] {
  return includesValue(NODE_ROLES, value) ? value : "member";
}

function toRefreshMode(value: unknown): ImageClusterRefreshMode {
  return includesValue(REFRESH_MODES, value) ? value : "incremental";
}

function finiteNumberOrZero(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

function finiteNonnegativeNumberOrZero(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : 0;
}

function toNumericRecord(value: Record<string, unknown> | undefined): Record<string, number> {
  const result: Record<string, number> = {};
  for (const [key, candidate] of Object.entries(value ?? {})) {
    if (typeof candidate === "number" && Number.isFinite(candidate)) {
      result[key] = candidate;
    }
  }
  return result;
}

function cloneOpenRecord(value: Record<string, unknown> | null | undefined): Record<string, unknown> {
  return { ...(value ?? {}) };
}

function cleanOptionalWeight(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : undefined;
}

function toWireWeights(weights: ImageClusterSimilarityWeights | null): WireImageClusterCreateRequest["similarity_weights"] {
  if (weights === null) return null;
  const result: NonNullable<WireImageClusterCreateRequest["similarity_weights"]> = {};
  const openclip = cleanOptionalWeight(weights.openclip);
  const dinov2 = cleanOptionalWeight(weights.dinov2);
  const color = cleanOptionalWeight(weights.color);
  const nearDuplicateHash = cleanOptionalWeight(weights.near_duplicate_hash);
  const compositionEdges = cleanOptionalWeight(weights.composition_edges);
  const cropLocal = cleanOptionalWeight(weights.crop_local);
  const texture = cleanOptionalWeight(weights.texture);
  const exifTimeDevice = cleanOptionalWeight(weights.exif_time_device);
  if (openclip !== undefined) result.openclip = openclip;
  if (dinov2 !== undefined) result.dinov2 = dinov2;
  if (color !== undefined) result.color = color;
  if (nearDuplicateHash !== undefined) result.near_duplicate_hash = nearDuplicateHash;
  if (compositionEdges !== undefined) result.composition_edges = compositionEdges;
  if (cropLocal !== undefined) result.crop_local = cropLocal;
  if (texture !== undefined) result.texture = texture;
  if (exifTimeDevice !== undefined) result.exif_time_device = exifTimeDevice;
  return result;
}

export function toImageClusterCreateRequest(payload: ImageClusterCreatePayload): WireImageClusterCreateRequest {
  const request: WireImageClusterCreateRequest = {
    root_id: payload.root_id,
    tightness: payload.tightness ?? "standard",
    similarity_preset: payload.similarity_preset ?? "balanced_visual",
    missing_vector_policy: payload.missing_vector_policy ?? "skip",
    large_scope_policy: payload.large_scope_policy ?? "degraded",
  };
  if (payload.folder_path !== undefined) request.folder_path = payload.folder_path;
  if (payload.media_types !== undefined) request.media_types = [...payload.media_types];
  if (payload.tag !== undefined) request.tag = payload.tag;
  if (payload.camera_model_include !== undefined) request.camera_model_include = [...payload.camera_model_include];
  if (payload.camera_model_exclude !== undefined) request.camera_model_exclude = [...payload.camera_model_exclude];
  if (payload.lens_model_include !== undefined) request.lens_model_include = [...payload.lens_model_include];
  if (payload.lens_model_exclude !== undefined) request.lens_model_exclude = [...payload.lens_model_exclude];
  if (payload.file_format_include !== undefined) request.file_format_include = [...payload.file_format_include];
  if (payload.file_format_exclude !== undefined) request.file_format_exclude = [...payload.file_format_exclude];
  if (payload.shot_year_include !== undefined) request.shot_year_include = [...payload.shot_year_include];
  if (payload.shot_year_exclude !== undefined) request.shot_year_exclude = [...payload.shot_year_exclude];
  if (payload.shot_month_include !== undefined) request.shot_month_include = [...payload.shot_month_include];
  if (payload.shot_month_exclude !== undefined) request.shot_month_exclude = [...payload.shot_month_exclude];
  if (payload.shot_day_include !== undefined) request.shot_day_include = [...payload.shot_day_include];
  if (payload.shot_day_exclude !== undefined) request.shot_day_exclude = [...payload.shot_day_exclude];
  if (payload.saved_view_id !== undefined) request.saved_view_id = payload.saved_view_id;
  if (payload.quick_view_id !== undefined) request.quick_view_id = payload.quick_view_id;
  if (payload.asset_ids !== undefined) request.asset_ids = [...payload.asset_ids];
  if (payload.similarity_weights !== undefined) request.similarity_weights = toWireWeights(payload.similarity_weights);
  return request;
}

export function toImageClusterDecisionRequest(
  decision: ImageClusterDecision,
  payload: Record<string, unknown> = {},
): WireImageClusterDecisionRequest {
  return { decision, payload: cloneOpenRecord(payload) };
}

export function toImageClusterBulkDecisionRequest(
  groupIds: string[],
  decision: ImageClusterDecision,
  payload: Record<string, unknown> = {},
): WireImageClusterBulkDecisionRequest {
  return { group_ids: [...groupIds], decision, payload: cloneOpenRecord(payload) };
}

export function toImageClusterSaveCollectionRequest(
  payload: ImageClusterSaveCollectionPayload,
): WireImageClusterSaveCollectionRequest {
  const request: WireImageClusterSaveCollectionRequest = { mode: payload.mode };
  if (payload.collection_name !== undefined) request.collection_name = payload.collection_name;
  if (payload.collection_id !== undefined) request.collection_id = payload.collection_id;
  if (payload.asset_ids !== undefined) request.asset_ids = payload.asset_ids === null ? null : [...payload.asset_ids];
  return request;
}

export function toImageClusterTagGroupRequest(payload: ImageClusterTagGroupPayload): WireImageClusterTagGroupRequest {
  const request: WireImageClusterTagGroupRequest = {
    mode: payload.mode,
    tags: [...payload.tags],
  };
  if (payload.asset_ids !== undefined) request.asset_ids = payload.asset_ids === null ? null : [...payload.asset_ids];
  return request;
}

export function toImageClusterRefreshRequest(mode: ImageClusterRefreshMode = "incremental"): WireImageClusterRefreshRequest {
  return { mode };
}

function toAsset(wire: WireAsset): Asset {
  return {
    asset_id: wire.asset_id,
    root_id: wire.root_id,
    root_name: wire.root_name ?? "",
    relative_path: wire.relative_path,
    size_bytes: wire.size_bytes,
    mtime_ns: wire.mtime_ns,
    file_format: wire.file_format,
    media_type: wire.media_type,
    is_raw: wire.is_raw ?? undefined,
    camera_make: wire.camera_make ?? null,
    camera_model: wire.camera_model ?? null,
    lens_model: wire.lens_model ?? null,
    shot_at: wire.shot_at ?? null,
    scan_status: wire.scan_status,
    scan_error: wire.scan_error ?? null,
    file_status: includesValue(FILE_STATUSES, wire.file_status) ? wire.file_status : undefined,
    thumbnail_status: wire.thumbnail_status ?? null,
    embedding_status: includesValue(EMBEDDING_STATUSES, wire.embedding_status) ? wire.embedding_status : undefined,
    embedding_model_id: wire.embedding_model_id ?? null,
    updated_at: wire.updated_at,
    score: wire.score ?? undefined,
    segment_id: wire.segment_id ?? undefined,
    segment_type: wire.segment_type ?? undefined,
    segment_label: wire.segment_label ?? undefined,
    shot_index: wire.shot_index ?? undefined,
    start_ms: wire.start_ms ?? undefined,
    end_ms: wire.end_ms ?? undefined,
    keyframe_ms: wire.keyframe_ms ?? undefined,
    model_id: wire.model_id ?? undefined,
    tags: [...(wire.tags ?? [])],
    metadata: { ...(wire.metadata ?? {}) },
    segments: (wire.segments ?? []).map((segment) => ({ ...segment })),
  };
}

function toSimilarityProfile(wire: WireSimilarityProfile): ImageClusterSimilarityProfile {
  return {
    preset: toSimilarityPreset(wire.preset) ?? "balanced_visual",
    preset_label: wire.preset_label,
    weights: {
      openclip: finiteNonnegativeNumberOrZero(wire.weights.openclip),
      dinov2: finiteNonnegativeNumberOrZero(wire.weights.dinov2),
      color: finiteNonnegativeNumberOrZero(wire.weights.color),
      near_duplicate_hash: finiteNonnegativeNumberOrZero(wire.weights.near_duplicate_hash),
      composition_edges: finiteNonnegativeNumberOrZero(wire.weights.composition_edges),
      crop_local: finiteNonnegativeNumberOrZero(wire.weights.crop_local),
      texture: finiteNonnegativeNumberOrZero(wire.weights.texture),
      exif_time_device: finiteNonnegativeNumberOrZero(wire.weights.exif_time_device),
    },
    weight_source: toWeightSource(wire.weight_source) ?? "preset",
    active_features: [...(wire.active_features ?? [])],
  };
}

function toNode(wire: WireImageClusterNode): ImageClusterNode {
  return {
    asset: toAsset(wire.asset),
    role: toNodeRole(wire.role),
    similarity_to_representative: wire.similarity_to_representative ?? null,
  };
}

function toEdge(wire: WireImageClusterEdge): ImageClusterEdge {
  return {
    source_asset_id: wire.source_asset_id,
    target_asset_id: wire.target_asset_id,
    similarity: wire.similarity,
  };
}

function toFeatureAvailability(wire: WireFeatureAvailability): ImageClusterFeatureAvailability {
  return {
    feature_id: wire.feature_id,
    label: wire.label,
    available: wire.available,
    reason: wire.reason ?? null,
    available_images: wire.available_images ?? null,
    missing_images: wire.missing_images ?? null,
  };
}

function toWeightedSimilaritySummary(wire: WireWeightedSimilaritySummary): ImageClusterWeightedSimilaritySummary {
  return {
    active_weight_total: finiteNumberOrZero(wire.active_weight_total),
    normalized_weights: toNumericRecord(wire.normalized_weights),
    note: wire.note ?? null,
  };
}

function toMapLayout(wire: WireMapLayout): ImageClusterMapLayout {
  return {
    method: wire.method,
    random_seed: wire.random_seed ?? null,
    coordinate_space: wire.coordinate_space,
    point_count: wire.point_count,
  };
}

function toMapNode(wire: WireMapNode): ImageClusterMapNode {
  return {
    asset_id: wire.asset_id,
    cluster_id: wire.cluster_id ?? null,
    role: toNodeRole(wire.role),
    asset: wire.asset == null ? null : toAsset(wire.asset),
    x: wire.x,
    y: wire.y,
    z: wire.z ?? 0.5,
    similarity_to_representative: wire.similarity_to_representative ?? null,
  };
}

function toMapEdge(wire: WireMapEdge): ImageClusterMapEdge {
  return {
    cluster_id: wire.cluster_id ?? null,
    source_asset_id: wire.source_asset_id,
    target_asset_id: wire.target_asset_id,
    similarity: wire.similarity,
  };
}

export function toImageClusterJob(wire: WireImageClusterJob): ImageClusterJob {
  return {
    job_id: wire.job_id,
    root_id: wire.root_id,
    status: wire.status,
    scan_phase: wire.scan_phase,
    run_id: wire.run_id ?? null,
    tightness: toTightness(wire.tightness) ?? "standard",
    similarity_profile: wire.similarity_profile == null ? null : toSimilarityProfile(wire.similarity_profile),
    algorithm_mode: toAlgorithmMode(wire.algorithm_mode) ?? null,
    result_ready: wire.result_ready,
    result_path: wire.result_path ?? null,
    total_images: wire.total_images ?? null,
    vector_images: wire.vector_images ?? null,
    missing_vectors: wire.missing_vectors ?? null,
    clustered_images: wire.clustered_images ?? null,
    singleton_images: wire.singleton_images ?? null,
    cluster_count: wire.cluster_count ?? null,
    error_message: wire.error_message ?? null,
    progress: wire.progress == null ? null : cloneOpenRecord(wire.progress),
  };
}

export function toImageClusterGroup(wire: WireImageClusterGroup): ImageClusterGroup {
  return {
    cluster_id: wire.cluster_id,
    group_id: wire.group_id ?? null,
    canonical_group_id: wire.canonical_group_id ?? null,
    label: wire.label,
    status: toGroupStatus(wire.status) ?? null,
    reviewed: wire.reviewed ?? null,
    collection_id: wire.collection_id ?? null,
    size: wire.size,
    average_similarity: wire.average_similarity ?? null,
    max_similarity: wire.max_similarity ?? null,
    representative_asset_id: wire.representative_asset_id ?? null,
    preview_nodes: (wire.preview_nodes ?? []).map(toNode),
    preview_edges: (wire.preview_edges ?? []).map(toEdge),
    edge_count: wire.edge_count,
  };
}

export function toImageClusterResult(wire: WireImageClusterResult): ImageClusterResult {
  return {
    job: toImageClusterJob(wire.job),
    run_id: wire.run_id ?? null,
    generated_at: wire.generated_at ?? null,
    scope_label: wire.scope_label ?? null,
    scope_hash: wire.scope_hash ?? null,
    model_id: wire.model_id ?? null,
    qdrant_collection: wire.qdrant_collection ?? null,
    tightness: toTightness(wire.tightness) ?? "standard",
    similarity_profile: wire.similarity_profile == null ? null : toSimilarityProfile(wire.similarity_profile),
    feature_availability: (wire.feature_availability ?? []).map(toFeatureAvailability),
    weighted_similarity_summary:
      wire.weighted_similarity_summary == null ? null : toWeightedSimilaritySummary(wire.weighted_similarity_summary),
    missing_vector_policy: toMissingVectorPolicy(wire.missing_vector_policy) ?? null,
    large_scope_policy: toLargeScopePolicy(wire.large_scope_policy) ?? null,
    algorithm_mode: toAlgorithmMode(wire.algorithm_mode) ?? null,
    stale: wire.stale ?? null,
    total_images: wire.total_images,
    vector_images: wire.vector_images,
    missing_vectors: wire.missing_vectors,
    clustered_images: wire.clustered_images,
    singleton_images: wire.singleton_images,
    cluster_count: wire.cluster_count,
    warnings: [...(wire.warnings ?? [])],
    map_layout: wire.map_layout == null ? null : toMapLayout(wire.map_layout),
    map_nodes: (wire.map_nodes ?? []).map(toMapNode),
    map_edges: (wire.map_edges ?? []).map(toMapEdge),
    clusters: (wire.clusters ?? []).map(toImageClusterGroup),
    singletons: {
      count: wire.singletons.count,
      preview_nodes: (wire.singletons.preview_nodes ?? []).map(toNode),
    },
  };
}

export function toImageClusterGroupPage(wire: WireImageClusterGroupPage): ImageClusterGroupPage {
  return {
    job_id: wire.job_id,
    cluster_id: wire.cluster_id,
    page: wire.page,
    page_size: wire.page_size,
    total: wire.total,
    nodes: (wire.nodes ?? []).map(toNode),
    edges: (wire.edges ?? []).map(toEdge),
  };
}

export function toImageClusterRun(wire: WireImageClusterRun): ImageClusterRun {
  return {
    run_id: wire.run_id,
    job_id: wire.job_id ?? null,
    root_id: wire.root_id,
    scope_hash: wire.scope_hash,
    scope_label: wire.scope_label,
    settings_hash: wire.settings_hash,
    model_id: wire.model_id,
    qdrant_collection: wire.qdrant_collection,
    tightness: wire.tightness,
    similarity_preset: wire.similarity_preset,
    similarity_weights: toNumericRecord(wire.similarity_weights),
    algorithm_mode: wire.algorithm_mode ?? null,
    status: wire.status,
    generated_at: wire.generated_at,
    created_at: wire.created_at ?? null,
    updated_at: wire.updated_at ?? null,
    summary: cloneOpenRecord(wire.summary),
    warnings: [...(wire.warnings ?? [])],
    status_counts: toNumericRecord(wire.status_counts),
  };
}

export function toImageClusterRunGroups(wire: WireImageClusterRunGroups): ImageClusterRunGroups {
  return {
    run: toImageClusterRun(wire.run),
    page: wire.page,
    page_size: wire.page_size,
    total: wire.total,
    items: (wire.items ?? []).map(toImageClusterGroup),
  };
}

export function toImageClusterDecisionResponse(wire: WireImageClusterDecisionResponse): ImageClusterDecisionResponse {
  return {
    decision_id: wire.decision_id ?? null,
    run_id: wire.run_id,
    group_id: wire.group_id ?? null,
    decision: wire.decision,
    group: wire.group == null ? null : toImageClusterGroup(wire.group),
    target_type: wire.target_type ?? null,
    target_key: wire.target_key ?? null,
  };
}

function toBulkActionFailure(wire: WireImageClusterBulkAction["failed"] extends Array<infer Item> | undefined ? Item : never): BulkActionFailure {
  return {
    asset_id: wire.asset_id ?? null,
    group_id: wire.group_id ?? null,
    error: wire.error,
  };
}

export function toImageClusterActionBatch(wire: WireImageClusterBulkAction): ImageClusterActionBatch {
  return {
    batch_id: wire.batch_id ?? null,
    run_id: wire.run_id,
    action: wire.action,
    status: wire.status,
    updated_count: wire.updated_count,
    added_count: wire.added_count,
    skipped_count: wire.skipped_count,
    failed: (wire.failed ?? []).map(toBulkActionFailure),
    result: cloneOpenRecord(wire.result),
  };
}

function toExplanationFeature(wire: WireExplanationFeature): ImageClusterExplanationFeature {
  return {
    feature_id: wire.feature_id,
    label: wire.label,
    weight: wire.weight,
    raw_score: wire.raw_score ?? null,
    normalized_weight: wire.normalized_weight,
    contribution: wire.contribution,
    available: wire.available,
  };
}

function toEdgeExplanation(wire: WireEdgeExplanation): ImageClusterEdgeExplanation {
  return {
    source_asset_id: wire.source_asset_id,
    target_asset_id: wire.target_asset_id,
    similarity: wire.similarity,
    features: (wire.features ?? []).map(toExplanationFeature),
    missing_features: [...(wire.missing_features ?? [])],
    summary: wire.summary ?? null,
    caveats: [...(wire.caveats ?? [])],
  };
}

function toExplanationEdge(wire: WireExplanationEdge): ImageClusterExplanation["edges"][number] {
  return {
    source_asset_id: wire.source_asset_id,
    target_asset_id: wire.target_asset_id,
    similarity: wire.similarity,
    explanation: toEdgeExplanation(wire.explanation),
  };
}

export function toImageClusterExplanation(wire: WireImageClusterExplanation): ImageClusterExplanation {
  return {
    run_id: wire.run_id,
    group_id: wire.group_id,
    representative_asset_id: wire.representative_asset_id ?? null,
    summary: wire.summary,
    edges: (wire.edges ?? []).map(toExplanationEdge),
    warnings: [...(wire.warnings ?? [])],
  };
}

export function toImageClusterRefreshResponse(wire: WireImageClusterRefreshResponse): ImageClusterRefreshResponse {
  return {
    run_id: wire.run_id,
    mode: toRefreshMode(wire.mode),
    requires_full_rerun: wire.requires_full_rerun,
    message: wire.message,
  };
}
