import { useState } from "react";
import { rootsApi, systemApi } from "../api";
import { runtime } from "../runtime";
import type { LibraryRoot, LibraryRootTree, RelinkCandidate } from "../types";

export function useRelink({
  selectedRootId,
  setError,
  refreshAll,
}: {
  selectedRootId: string;
  setError: (value: string) => void;
  refreshAll: (options?: { forceAssets?: boolean }) => Promise<void>;
}) {
  const [rootLocateTarget, setRootLocateTarget] = useState<LibraryRootTree | null>(null);
  const [relinkCandidates, setRelinkCandidates] = useState<RelinkCandidate[]>([]);
  const [relinkPath, setRelinkPath] = useState("");
  const [autoUpdateChildren, setAutoUpdateChildren] = useState(true);

  async function locateRoot(root: LibraryRoot, path: string, autoChildren: boolean) {
    try {
      await rootsApi.locateRoot(root.root_id, path, autoChildren);
      setRootLocateTarget(null);
      setRelinkPath("");
      await refreshAll({ forceAssets: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "重新定位目录失败");
    }
  }

  async function chooseRelinkFolder() {
    try {
      const picked = runtime.isDesktop() ? await runtime.pickDirectory(relinkPath || null) : await systemApi.pickDirectory(relinkPath || null);
      if (picked?.path) setRelinkPath(picked.path);
    } catch (err) {
      setError(err instanceof Error ? err.message : "选择重连目录失败");
    }
  }

  async function filenameRelink(rootId: string, folderPath = "") {
    if (!relinkPath.trim()) {
      setError("请先选择用于重连的新目录");
      return;
    }
    try {
      await rootsApi.relinkScanByFilename({ root_id: rootId, search_path: relinkPath.trim(), folder_path: folderPath });
      setRelinkCandidates(await rootsApi.relinkCandidates(rootId));
      await refreshAll({ forceAssets: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "按文件名匹配失败");
    }
  }

  async function hashRelink(rootId: string, folderPath = "") {
    if (!relinkPath.trim()) {
      setError("请先选择用于重连的新目录");
      return;
    }
    try {
      await rootsApi.relinkScanByHash({ root_id: rootId, search_path: relinkPath.trim(), folder_path: folderPath, algorithm: "xxhash64" });
      setRelinkCandidates(await rootsApi.relinkCandidates(rootId));
      await refreshAll({ forceAssets: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "哈希深度匹配失败");
    }
  }

  async function acceptRelink(candidateId: string) {
    try {
      await rootsApi.acceptRelinkCandidate(candidateId);
      if (selectedRootId) setRelinkCandidates(await rootsApi.relinkCandidates(selectedRootId));
      await refreshAll({ forceAssets: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "确认重连候选失败");
    }
  }

  async function rejectRelink(candidateId: string) {
    try {
      await rootsApi.rejectRelinkCandidate(candidateId);
      if (selectedRootId) setRelinkCandidates(await rootsApi.relinkCandidates(selectedRootId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "拒绝重连候选失败");
    }
  }

  return {
    rootLocateTarget,
    setRootLocateTarget,
    relinkCandidates,
    setRelinkCandidates,
    relinkPath,
    setRelinkPath,
    autoUpdateChildren,
    setAutoUpdateChildren,
    locateRoot,
    chooseRelinkFolder,
    filenameRelink,
    hashRelink,
    acceptRelink,
    rejectRelink,
  };
}
