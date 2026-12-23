import type React from "react";

export type RightRailChromeProps = {
  collapsed: boolean;
  onToggleCollapsed: () => void;
  onResizeStart: (event: React.MouseEvent<HTMLButtonElement>) => void;
};

export function RightRailChrome({ collapsed, onToggleCollapsed, onResizeStart }: RightRailChromeProps) {
  return (
    <>
      <button
        className="collapse-strip rail-collapse-right"
        title={collapsed ? "展开右栏" : "收起右栏"}
        onClick={onToggleCollapsed}
        aria-label={collapsed ? "展开右栏" : "收起右栏"}
      />
      <button
        className="rail-resize-handle rail-resize-right"
        title="拖动调整右栏宽度"
        onMouseDown={onResizeStart}
        aria-label="拖动调整右栏宽度"
      />
    </>
  );
}
