import { FolderOpen, ListFilter } from "lucide-react";
import { PanelHeader } from "../PanelHeader";
import { basename } from "../../utils/gallery";
import type { RelinkPanelProps } from "./types";

export function LeftSidebarRelinkPanel(props: RelinkPanelProps) {
  return (
    <section className="panel">
      <PanelHeader icon={<FolderOpen size={15} />} title="目录重连" />
      <div className="root-form">
        <input value={props.relinkPath} onChange={(event) => props.setRelinkPath(event.target.value)} placeholder="新的目录路径" />
        <button title="选择目录" onClick={props.chooseRelinkFolder}>
          <FolderOpen size={16} />
        </button>
        <button
          title="按文件名查找候选"
          onClick={() => props.selectedRootId && props.filenameRelink(props.selectedRootId, props.selectedFolderPath)}
          disabled={!props.selectedRootId || !props.relinkPath.trim()}
        >
          <ListFilter size={16} />
        </button>
      </div>
      {props.relinkCandidates.slice(0, 8).map((candidate) => (
        <div className="relink-candidate" key={candidate.candidate_id}>
          <strong>{basename(candidate.old_relative_path)}</strong>
          <span>{candidate.match_method} · {candidate.confidence}</span>
          <small title={candidate.new_relative_path}>{candidate.new_relative_path}</small>
          <div>
            <button onClick={() => props.acceptRelink(candidate.candidate_id)}>接受</button>
            <button onClick={() => props.rejectRelink(candidate.candidate_id)}>拒绝</button>
          </div>
        </div>
      ))}
      {!props.relinkCandidates.length && <p className="empty-copy">暂无重连候选</p>}
    </section>
  );
}
