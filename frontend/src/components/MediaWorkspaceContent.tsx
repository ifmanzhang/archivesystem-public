import type React from "react";
import type { CanonicalJob } from "../features/jobs";
import type { Asset, EmbeddingCoverage, MetadataCoverage, ThumbnailCoverage } from "../types";
import { LazyImageClusterWorkspace, type ImageClustersController } from "../features/image-clusters";
import type { ImageLoupeController } from "../hooks/useImageLoupeAdjustments";
import type { CenterMode } from "../hooks/useWorkspaceNavigation";
import { assetItemKey, assetTitle } from "../utils/gallery";
import { GridView } from "./GalleryGrid";
import { ImageLoupeView } from "./ImageLoupeView";
import { StatusStrip } from "./StatusStrip";
import { VideoLoupeView } from "./VideoLoupeView";
import type { ExplorerContextTarget } from "./ExplorerContextMenu";

type ViewMode = "browse" | "search";

export function MediaWorkspaceContent({
  error,
  thumbnailCoverage,
  coverage,
  metadataCoverage,
  activeJobs,
  centerMode,
  imageClusters,
  imageLoupe,
  selected,
  visibleAssets,
  totalAssets,
  viewMode,
  thumbnailColumns,
  showAdjustedThumbnails,
  thumbnailReloadToken,
  loupeLayoutFitKey,
  isLibraryWorkspace,
  onCloseLoupe,
  onOpenClusterAsset,
  onBackToGrid,
  onPrevious,
  onNext,
  onSelect,
  onOpen,
  onSimilar,
  onNearEnd,
  onOpenInExplorer,
}: {
  error: string;
  thumbnailCoverage: ThumbnailCoverage | null;
  coverage: EmbeddingCoverage | null;
  metadataCoverage: MetadataCoverage | null;
  activeJobs: CanonicalJob[];
  centerMode: CenterMode;
  imageClusters: ImageClustersController;
  imageLoupe: ImageLoupeController;
  selected: Asset | null;
  visibleAssets: Asset[];
  totalAssets: number;
  viewMode: ViewMode;
  thumbnailColumns: number;
  showAdjustedThumbnails: boolean;
  thumbnailReloadToken: number;
  loupeLayoutFitKey?: string;
  isLibraryWorkspace: boolean;
  onCloseLoupe: () => void;
  onOpenClusterAsset: (asset: Asset) => void;
  onBackToGrid: () => void;
  onPrevious: () => void;
  onNext: () => void;
  onSelect: (asset: Asset) => void;
  onOpen: (asset: Asset) => void;
  onSimilar: (asset: Asset) => void;
  onNearEnd: () => void;
  onOpenInExplorer: (event: React.MouseEvent, title: string, target: ExplorerContextTarget) => void;
}) {
  const duplicateClusterError = centerMode === "cluster" && Boolean(error) && error === imageClusters.clusterError;
  const visibleError = duplicateClusterError ? "" : error;

  return (
    <>
      {visibleError && <div className="error-banner">{visibleError}</div>}

      {centerMode !== "cluster" && (
        <StatusStrip
          thumbnailCoverage={thumbnailCoverage}
          coverage={coverage}
          metadataCoverage={metadataCoverage}
          activeJobs={activeJobs}
          visibleAssets={visibleAssets}
          totalAssets={totalAssets}
          viewMode={viewMode}
        />
      )}

      {centerMode === "cluster" ? (
        <LazyImageClusterWorkspace
          imageClusters={imageClusters}
          onBackToGrid={onBackToGrid}
          onOpenAsset={onOpenClusterAsset}
        />
      ) : centerMode === "loupe" && selected?.media_type === "image" ? (
        <ImageLoupeView
          asset={selected}
          loupe={imageLoupe}
          layoutFitKey={loupeLayoutFitKey}
          onClose={onCloseLoupe}
          onPrevious={onPrevious}
          onNext={onNext}
        />
      ) : centerMode === "loupe" && selected?.media_type === "video" ? (
        <VideoLoupeView asset={selected} onClose={onCloseLoupe} />
      ) : (
        <GridView
          assets={visibleAssets}
          totalAssets={viewMode === "search" ? visibleAssets.length : totalAssets}
          selectedId={assetItemKey(selected)}
          columnsPerRow={thumbnailColumns}
          preferAdjustedPreview={showAdjustedThumbnails}
          thumbnailReloadToken={thumbnailReloadToken}
          onSelect={onSelect}
          onOpen={onOpen}
          onSimilar={onSimilar}
          showSimilar={isLibraryWorkspace}
          onNearEnd={onNearEnd}
          onOpenInExplorer={(event, asset) =>
            onOpenInExplorer(event, assetTitle(asset), { kind: "asset", assetId: asset.asset_id })
          }
        />
      )}
    </>
  );
}
