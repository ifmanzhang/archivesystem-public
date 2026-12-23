import type { ImageLoupeController } from "../hooks/useImageLoupeAdjustments";
import type { Asset } from "../types";

type ImageAdjustmentWorkspaceActionsOptions = {
  selected: Asset | null;
  visibleAssets: Asset[];
  imageLoupe: ImageLoupeController;
  setThumbnailReloadToken: (value: number) => void;
  setError: (value: string) => void;
};

export function useImageAdjustmentWorkspaceActions({
  selected,
  visibleAssets,
  imageLoupe,
  setThumbnailReloadToken,
  setError,
}: ImageAdjustmentWorkspaceActionsOptions) {
  const targetIds =
    selected?.media_type === "image"
      ? visibleAssets.filter((asset) => asset.media_type === "image" && asset.asset_id !== selected.asset_id).map((asset) => asset.asset_id)
      : [];

  async function copyImageAdjustmentsToVisible() {
    if (!selected || selected.media_type !== "image" || targetIds.length === 0) return;
    try {
      await imageLoupe.copyAdjustmentsTo(targetIds);
      setThumbnailReloadToken(Date.now());
    } catch (err) {
      setError(err instanceof Error ? err.message : "复制调整失败");
    }
  }

  return {
    showAdjustedThumbnails: false,
    imageAdjustmentCopyTargetCount: targetIds.length,
    copyImageAdjustmentsToVisible,
  };
}
