import { useCallback, useMemo } from "react";
import type {
  ImageClusterCreatePayload,
  ImageClusterSimilarityPreset,
  ImageClusterSimilarityWeights,
  ImageClusterTightness,
} from "../models";
import type { Asset } from "../../../types";
import { clusterPayloadBase } from "./useImageClusterPayload";
import type {
  EffectiveClusterPolicies,
  ImageClusterScopeQueryParams,
  ViewMode,
} from "./useImageClusterPayload";
import { cleanImageClusterSimilarityWeights } from "../utils/similarity";

type UseImageClusterRequestPayloadOptions = {
  selectedRootId: string;
  selectedFolderPath: string;
  viewMode: ViewMode;
  visibleAssets: Asset[];
  assetQueryParams: (page?: number) => ImageClusterScopeQueryParams;
  clusterSimilarityPreset: ImageClusterSimilarityPreset;
  clusterSimilarityWeights: ImageClusterSimilarityWeights | null;
};

export function useImageClusterRequestPayload({
  selectedRootId,
  selectedFolderPath,
  viewMode,
  visibleAssets,
  assetQueryParams,
  clusterSimilarityPreset,
  clusterSimilarityWeights,
}: UseImageClusterRequestPayloadOptions) {
  const scopeKey = useMemo(() => {
    if (!selectedRootId) return "";
    return JSON.stringify({
      ...clusterPayloadBase(assetQueryParams(1)),
      root_id: selectedRootId,
      folder_path: selectedFolderPath,
      asset_ids: viewMode === "search" ? visibleAssets.map((asset) => asset.asset_id) : [],
    });
  }, [assetQueryParams, selectedFolderPath, selectedRootId, viewMode, visibleAssets]);

  const payloadForTightness = useCallback(
    (tightness: ImageClusterTightness, policies: EffectiveClusterPolicies = {}): ImageClusterCreatePayload => ({
      ...clusterPayloadBase(assetQueryParams(1)),
      root_id: selectedRootId,
      folder_path: selectedFolderPath || undefined,
      asset_ids: viewMode === "search" ? visibleAssets.map((asset) => asset.asset_id) : [],
      tightness,
      similarity_preset: clusterSimilarityPreset,
      similarity_weights: cleanImageClusterSimilarityWeights(clusterSimilarityWeights),
      missing_vector_policy: policies.missing_vector_policy || "skip",
      large_scope_policy: policies.large_scope_policy || "degraded",
    }),
    [assetQueryParams, clusterSimilarityPreset, clusterSimilarityWeights, selectedFolderPath, selectedRootId, viewMode, visibleAssets],
  );

  return { scopeKey, payloadForTightness };
}
