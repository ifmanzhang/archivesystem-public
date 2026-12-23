import { useEffect, useState } from "react";
import { runtime } from "../runtime";
import type { ExplorerContextMenuState, ExplorerContextTarget } from "../components/ExplorerContextMenu";

export function useExplorerContextMenu(setError: (value: string) => void) {
  const [explorerContextMenu, setExplorerContextMenu] = useState<ExplorerContextMenuState | null>(null);

  useEffect(() => {
    if (!explorerContextMenu) return;
    const close = () => setExplorerContextMenu(null);
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    window.addEventListener("click", close);
    window.addEventListener("keydown", closeOnEscape);
    return () => {
      window.removeEventListener("click", close);
      window.removeEventListener("keydown", closeOnEscape);
    };
  }, [explorerContextMenu]);

  function showExplorerContextMenu(event: React.MouseEvent, title: string, target: ExplorerContextTarget) {
    event.preventDefault();
    event.stopPropagation();
    setExplorerContextMenu({
      x: event.clientX,
      y: event.clientY,
      title,
      target,
    });
  }

  async function openContextTargetInExplorer(target: ExplorerContextTarget) {
    try {
      if (target.kind === "asset") {
        await runtime.revealAssetInExplorer(target.assetId);
      } else {
        await runtime.openFolderInExplorer(target.rootId, target.folderPath);
      }
      setExplorerContextMenu(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法在资源管理器中打开路径");
      setExplorerContextMenu(null);
    }
  }

  return {
    explorerContextMenu,
    setExplorerContextMenu,
    showExplorerContextMenu,
    openContextTargetInExplorer,
  };
}
