import type React from "react";
import type { Asset } from "../types";
import { assetItemKey, assetTitle } from "../utils/gallery";
import type { ExplorerContextTarget } from "./ExplorerContextMenu";
import { Filmstrip } from "./Filmstrip";

export function FilmstripPanel({
  collapsed,
  setCollapsed,
  startResize,
  assets,
  selected,
  thumbnailReloadToken,
  onSelect,
  onOpen,
  onOpenInExplorer,
}: {
  collapsed: boolean;
  setCollapsed: (value: boolean) => void;
  startResize: React.MouseEventHandler<HTMLButtonElement>;
  assets: Asset[];
  selected: Asset | null;
  thumbnailReloadToken: number;
  onSelect: (asset: Asset) => void;
  onOpen: (asset: Asset) => void;
  onOpenInExplorer: (event: React.MouseEvent, title: string, target: ExplorerContextTarget) => void;
}) {
  return (
    <div className={collapsed ? "filmstrip-shell collapsed" : "filmstrip-shell"}>
      <button
        className="filmstrip-resize-handle"
        title="拖动调整胶片条高度"
        onMouseDown={startResize}
        aria-label="拖动调整胶片条高度"
      />
      <button
        className="collapse-strip filmstrip-collapse"
        title={collapsed ? "展开胶片条" : "收起胶片条"}
        onClick={() => setCollapsed(!collapsed)}
        aria-label={collapsed ? "展开胶片条" : "收起胶片条"}
      />
      {!collapsed && (
        <Filmstrip
          assets={assets}
          selectedId={assetItemKey(selected)}
          thumbnailReloadToken={thumbnailReloadToken}
          onSelect={onSelect}
          onOpen={onOpen}
          onOpenInExplorer={(event, asset) =>
            onOpenInExplorer(event, assetTitle(asset), { kind: "asset", assetId: asset.asset_id })
          }
        />
      )}
    </div>
  );
}
