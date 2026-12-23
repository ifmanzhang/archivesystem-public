import { lazy, Suspense } from "react";
import type { ClusterRightRailSummaryProps, ImageClusterWorkspaceProps } from "./presentationContracts";

type ImageClusterPresentationModule = typeof import("./presentation");

let presentationPromise: Promise<ImageClusterPresentationModule> | null = null;

function loadImageClusterPresentation() {
  presentationPromise ??= import("./presentation");
  return presentationPromise;
}

const ImageClusterWorkspacePresentation = lazy(() =>
  loadImageClusterPresentation().then((presentation) => ({ default: presentation.ImageClusterWorkspace })),
);

const ClusterRightRailSummaryPresentation = lazy(() =>
  loadImageClusterPresentation().then((presentation) => ({ default: presentation.ClusterRightRailSummary })),
);

export function LazyImageClusterWorkspace(props: ImageClusterWorkspaceProps) {
  return (
    <Suspense fallback={<ImageClusterPresentationFallback placement="workspace" />}>
      <ImageClusterWorkspacePresentation {...props} />
    </Suspense>
  );
}

export function LazyClusterRightRailSummary(props: ClusterRightRailSummaryProps) {
  return (
    <Suspense fallback={<ImageClusterPresentationFallback placement="right-rail" />}>
      <ClusterRightRailSummaryPresentation {...props} />
    </Suspense>
  );
}

export function preloadImageClusterPresentation() {
  return loadImageClusterPresentation();
}

function ImageClusterPresentationFallback({ placement }: { placement: "workspace" | "right-rail" }) {
  const className =
    placement === "right-rail"
      ? "right-panel-content cluster-presentation-loading cluster-presentation-loading-right-rail"
      : "cluster-presentation-loading cluster-presentation-loading-workspace";
  return (
    <div className={className} role="status" aria-live="polite">
      {placement === "right-rail" ? "正在加载聚类摘要…" : "正在加载聚类工作台…"}
    </div>
  );
}
