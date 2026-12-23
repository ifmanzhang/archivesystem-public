import { lazy, Suspense, type ComponentType } from "react";
import type {
  StorageManagementWorkspaceProps,
  StorageRightRailSummaryProps,
  StorageSidebarProps,
} from "./presentationContracts";

type StoragePresentationModule = {
  StorageManagementWorkspace: ComponentType<StorageManagementWorkspaceProps>;
  StorageSidebar: ComponentType<StorageSidebarProps>;
  StorageRightRailSummary: ComponentType<StorageRightRailSummaryProps>;
};

let presentationPromise: Promise<StoragePresentationModule> | null = null;

function loadStoragePresentation() {
  presentationPromise ??= import("./presentation");
  return presentationPromise;
}

const StorageManagementWorkspacePresentation = lazy(() =>
  loadStoragePresentation().then((presentation) => ({ default: presentation.StorageManagementWorkspace })),
);

const StorageSidebarPresentation = lazy(() =>
  loadStoragePresentation().then((presentation) => ({ default: presentation.StorageSidebar })),
);

const StorageRightRailSummaryPresentation = lazy(() =>
  loadStoragePresentation().then((presentation) => ({ default: presentation.StorageRightRailSummary })),
);

export function LazyStorageManagementWorkspace(props: StorageManagementWorkspaceProps) {
  return (
    <Suspense fallback={<StoragePresentationFallback placement="workspace" />}>
      <StorageManagementWorkspacePresentation {...props} />
    </Suspense>
  );
}

export function LazyStorageSidebar(props: StorageSidebarProps) {
  return (
    <Suspense fallback={<StoragePresentationFallback placement="left-rail" />}>
      <StorageSidebarPresentation {...props} />
    </Suspense>
  );
}

export function LazyStorageRightRailSummary(props: StorageRightRailSummaryProps) {
  return (
    <Suspense fallback={<StoragePresentationFallback placement="right-rail" />}>
      <StorageRightRailSummaryPresentation {...props} />
    </Suspense>
  );
}

export function preloadStoragePresentation() {
  return loadStoragePresentation();
}

function StoragePresentationFallback({ placement }: { placement: "workspace" | "left-rail" | "right-rail" }) {
  const className =
    placement === "workspace"
      ? "storage-workspace storage-presentation-loading storage-presentation-loading-workspace"
      : placement === "left-rail"
        ? "diagnostic-rail-card storage-presentation-loading storage-presentation-loading-left-rail"
        : "right-panel-content storage-presentation-loading storage-presentation-loading-right-rail";
  const label =
    placement === "workspace" ? "正在加载数据管理…" : placement === "left-rail" ? "正在加载管理工具…" : "正在加载数据计划…";
  return (
    <div className={className} role="status" aria-live="polite">
      {label}
    </div>
  );
}
