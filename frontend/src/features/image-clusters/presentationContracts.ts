import type { Asset } from "../../types";
import type { ImageClustersController } from "./hooks/useImageClusters";

export type ImageClusterWorkspaceProps = {
  imageClusters: ImageClustersController;
  onBackToGrid: () => void;
  onOpenAsset: (asset: Asset) => void;
};

export type ClusterRightRailSummaryProps = {
  imageClusters: ImageClustersController;
};
