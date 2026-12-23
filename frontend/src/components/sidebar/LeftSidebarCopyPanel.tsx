import { CopyLocationPanel } from "../CopyLocationPanel";
import type { CopySidebarProps } from "./types";

export function LeftSidebarCopyPanel(props: CopySidebarProps) {
  return (
    <CopyLocationPanel
      kind="source"
      paths={props.copySourcePaths}
      activeJob={props.selectedCopyJob}
      onChoose={props.onAddCopySource}
      onRemove={props.onRemoveCopySource}
    />
  );
}
