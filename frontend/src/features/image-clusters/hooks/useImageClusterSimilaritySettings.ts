import { useCallback, useState } from "react";
import type { ImageClusterSimilarityPreset, ImageClusterSimilarityWeights } from "../models";
import {
  DEFAULT_IMAGE_CLUSTER_SIMILARITY_PRESET,
  cleanImageClusterSimilarityWeights,
  loadStoredImageClusterSimilarity,
  storeImageClusterSimilarity,
} from "../utils/similarity";

export function useImageClusterSimilaritySettings() {
  const [clusterSimilarityPreset, setClusterSimilarityPresetState] = useState<ImageClusterSimilarityPreset>(() => {
    return loadStoredImageClusterSimilarity()?.preset || DEFAULT_IMAGE_CLUSTER_SIMILARITY_PRESET;
  });
  const [clusterSimilarityWeights, setClusterSimilarityWeightsState] = useState<ImageClusterSimilarityWeights | null>(() => {
    return loadStoredImageClusterSimilarity()?.weights || null;
  });

  const setClusterSimilarityPreset = useCallback(
    (preset: ImageClusterSimilarityPreset) => {
      setClusterSimilarityPresetState(preset);
      storeImageClusterSimilarity(preset, clusterSimilarityWeights);
    },
    [clusterSimilarityWeights],
  );

  const setClusterSimilarityWeights = useCallback(
    (weights: ImageClusterSimilarityWeights | null) => {
      const cleaned = cleanImageClusterSimilarityWeights(weights);
      setClusterSimilarityWeightsState(cleaned);
      storeImageClusterSimilarity(clusterSimilarityPreset, cleaned);
    },
    [clusterSimilarityPreset],
  );

  return {
    clusterSimilarityPreset,
    clusterSimilarityWeights,
    setClusterSimilarityPreset,
    setClusterSimilarityWeights,
  };
}
