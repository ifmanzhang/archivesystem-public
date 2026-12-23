import { useState } from "react";
import { assetsApi } from "../api";
import type { Asset } from "../types";
import type { CenterMode } from "./useWorkspaceNavigation";
import { assetItemKey } from "../utils/gallery";

export function useAssetSelection({
  visibleAssets,
  setCenterMode,
  setError,
}: {
  visibleAssets: Asset[];
  setCenterMode: (value: CenterMode) => void;
  setError: (value: string) => void;
}) {
  const [selected, setSelected] = useState<Asset | null>(null);

  async function selectAsset(asset: Asset) {
    try {
      const detail = await assetsApi.asset(asset.asset_id);
      setSelected({
        ...detail,
        score: asset.score,
        segment_id: asset.segment_id,
        segment_type: asset.segment_type,
        segment_label: asset.segment_label,
        shot_index: asset.shot_index,
        start_ms: asset.start_ms,
        end_ms: asset.end_ms,
        keyframe_ms: asset.keyframe_ms,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "读取素材详情失败");
    }
  }

  function openLoupe(asset: Asset) {
    if (!["image", "video"].includes(asset.media_type)) return;
    setSelected(asset);
    setCenterMode("loupe");
    void selectAsset(asset);
  }

  function moveLoupe(step: number) {
    if (!selected) return;
    const images = visibleAssets.filter((asset) => asset.media_type === "image");
    const currentIndex = images.findIndex((asset) => assetItemKey(asset) === assetItemKey(selected));
    if (currentIndex < 0 || images.length < 2) return;
    openLoupe(images[(currentIndex + step + images.length) % images.length]);
  }

  return {
    selected,
    setSelected,
    selectAsset,
    openLoupe,
    moveLoupe,
  };
}
