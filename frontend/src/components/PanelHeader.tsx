import type { ReactNode } from "react";

export function PanelHeader({ icon, title }: { icon: ReactNode; title: string }) {
  return (
    <div className="panel-header">
      {icon}
      <span>{title}</span>
    </div>
  );
}
