export type ExplorerContextTarget =
  | { kind: "asset"; assetId: string }
  | { kind: "folder"; rootId: string; folderPath: string };

export type ExplorerContextMenuState = {
  x: number;
  y: number;
  title: string;
  target: ExplorerContextTarget;
};

export function ExplorerContextMenu({
  menu,
  onOpen,
  onClose,
}: {
  menu: ExplorerContextMenuState;
  onOpen: () => void;
  onClose: () => void;
}) {
  return (
    <div
      className="explorer-context-menu"
      style={{ left: menu.x, top: menu.y }}
      onClick={(event) => event.stopPropagation()}
      onContextMenu={(event) => event.preventDefault()}
    >
      <div className="explorer-context-title">{menu.title}</div>
      <button onClick={onOpen}>在资源管理器中打开</button>
      <button onClick={onClose}>取消</button>
    </div>
  );
}
