import { rootsApi } from "../api/roots";
import { storageApi } from "../features/storage/api/storage";
import type { Asset, LibraryRoot } from "../types";
import type { CenterMode } from "./useWorkspaceNavigation";

export function useRootRemoval({
  selectedRootId,
  selected,
  setSelectedRootId,
  setSelectedFolderPath,
  setSelectedFolders,
  setSelected,
  setCenterMode,
  setRootDeleteTarget,
  setError,
  refreshAll,
}: {
  selectedRootId: string;
  selected: Asset | null;
  setSelectedRootId: (value: string) => void;
  setSelectedFolderPath: (value: string) => void;
  setSelectedFolders: (value: { root_id: string; folder_path: string }[]) => void;
  setSelected: (value: Asset | null) => void;
  setCenterMode: (value: CenterMode) => void;
  setRootDeleteTarget: (root: LibraryRoot | null) => void;
  setError: (value: string) => void;
  refreshAll: (options?: { forceAssets?: boolean }) => Promise<void>;
}) {
  function clearRemovedRootSelection(root: LibraryRoot) {
    if (selectedRootId === root.root_id) {
      setSelectedRootId("");
      setSelectedFolderPath("");
      setSelectedFolders([]);
    }
    if (selected?.root_id === root.root_id) {
      setSelected(null);
      setCenterMode("grid");
    }
  }

  async function removeRoot(root: LibraryRoot, purgeGenerated: boolean) {
    try {
      await rootsApi.removeRoot(root.root_id, purgeGenerated);
      setRootDeleteTarget(null);
      clearRemovedRootSelection(root);
      await refreshAll({ forceAssets: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除目录失败");
    }
  }

  async function removeRootAfterCleanup(root: LibraryRoot, types: string[]) {
    try {
      const plan = await storageApi.createCleanupPlan({ root_id: root.root_id, folder_path: null, types });
      const executed = await storageApi.executeCleanupPlan({ plan_id: plan.plan_id, plan_hash: plan.plan_hash });
      if (executed.status !== "completed") {
        const failureCount = executed.failures?.length || 0;
        throw new Error(`清理未完成，失败项 ${failureCount} 个。目录不会被移除，请先重试清理。`);
      }
      await rootsApi.removeRoot(root.root_id, false);
      setRootDeleteTarget(null);
      clearRemovedRootSelection(root);
      await refreshAll({ forceAssets: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除目录前清理派生数据失败");
    }
  }

  return {
    removeRoot,
    removeRootAfterCleanup,
  };
}
