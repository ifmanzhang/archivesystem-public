import type { ImageClusterSimilarityPreset, ImageClusterSimilarityWeights } from "../models";

export const IMAGE_CLUSTER_SIMILARITY_WEIGHT_KEYS = [
  "openclip",
  "dinov2",
  "color",
  "near_duplicate_hash",
  "composition_edges",
  "crop_local",
  "texture",
  "exif_time_device",
] as const;

export const IMAGE_CLUSTER_SIMILARITY_PRESET_LABELS: Record<ImageClusterSimilarityPreset, string> = {
  balanced_visual: "视觉综合",
  near_duplicate: "近重复",
  semantic: "语义优先",
  color_mood: "颜色氛围",
  time_place: "时间地点",
};

export const IMAGE_CLUSTER_SIMILARITY_PRESET_WEIGHTS: Record<ImageClusterSimilarityPreset, Required<ImageClusterSimilarityWeights>> = {
  balanced_visual: {
    openclip: 35,
    dinov2: 25,
    color: 10,
    near_duplicate_hash: 5,
    composition_edges: 10,
    crop_local: 10,
    texture: 3,
    exif_time_device: 2,
  },
  near_duplicate: {
    openclip: 10,
    dinov2: 15,
    color: 15,
    near_duplicate_hash: 25,
    composition_edges: 10,
    crop_local: 20,
    texture: 5,
    exif_time_device: 0,
  },
  semantic: {
    openclip: 60,
    dinov2: 25,
    color: 5,
    near_duplicate_hash: 0,
    composition_edges: 3,
    crop_local: 5,
    texture: 0,
    exif_time_device: 2,
  },
  color_mood: {
    openclip: 15,
    dinov2: 10,
    color: 45,
    near_duplicate_hash: 5,
    composition_edges: 5,
    crop_local: 5,
    texture: 10,
    exif_time_device: 5,
  },
  time_place: {
    openclip: 20,
    dinov2: 15,
    color: 10,
    near_duplicate_hash: 0,
    composition_edges: 5,
    crop_local: 5,
    texture: 0,
    exif_time_device: 45,
  },
};

export const DEFAULT_IMAGE_CLUSTER_SIMILARITY_PRESET: ImageClusterSimilarityPreset = "balanced_visual";
export const IMAGE_CLUSTER_SIMILARITY_STORAGE_KEY = "archive.imageClusterSimilarity.v2";

export function loadStoredImageClusterSimilarity():
  | { preset: ImageClusterSimilarityPreset; weights: ImageClusterSimilarityWeights | null }
  | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(IMAGE_CLUSTER_SIMILARITY_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as { preset?: string; weights?: ImageClusterSimilarityWeights | null };
    if (!parsed.preset || !(parsed.preset in IMAGE_CLUSTER_SIMILARITY_PRESET_LABELS)) return null;
    return {
      preset: parsed.preset as ImageClusterSimilarityPreset,
      weights: cleanImageClusterSimilarityWeights(parsed.weights),
    };
  } catch {
    return null;
  }
}

export function storeImageClusterSimilarity(preset: ImageClusterSimilarityPreset, weights: ImageClusterSimilarityWeights | null) {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(
    IMAGE_CLUSTER_SIMILARITY_STORAGE_KEY,
    JSON.stringify({ preset, weights: cleanImageClusterSimilarityWeights(weights) }),
  );
}

export function cleanImageClusterSimilarityWeights(weights: ImageClusterSimilarityWeights | null | undefined) {
  if (!weights) return null;
  const cleaned: ImageClusterSimilarityWeights = {};
  for (const key of IMAGE_CLUSTER_SIMILARITY_WEIGHT_KEYS) {
    const value = weights[key];
    if (typeof value === "number" && Number.isFinite(value) && value >= 0) {
      cleaned[key] = value;
    }
  }
  return Object.keys(cleaned).length > 0 ? cleaned : null;
}
