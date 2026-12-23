import { JobProgressPanel } from "../features/jobs";
import type { LeftSidebarProps } from "./sidebar/types";

export type { LeftSidebarProps } from "./sidebar/types";

export function LeftSidebar(props: LeftSidebarProps) {
  return (
    <aside className="left-rail">
      <button
        className="collapse-strip rail-collapse-left"
        title={props.leftRailCollapsed ? "展开" : "收起"}
        onClick={() => props.setLeftRailCollapsed(!props.leftRailCollapsed)}
        aria-label={props.leftRailCollapsed ? "展开" : "收起"}
      />
      <button
        className="rail-resize-handle rail-resize-left"
        title="拖动调整宽度"
        onMouseDown={(event) => props.startRailResize("left", event)}
        aria-label="拖动调整宽度"
      />
      {props.children}
      <JobProgressPanel jobs={props.activeJobs} onCancel={props.cancelJob} onPause={props.pauseJob} onResume={props.resumeJob} />
    </aside>
  );
}
