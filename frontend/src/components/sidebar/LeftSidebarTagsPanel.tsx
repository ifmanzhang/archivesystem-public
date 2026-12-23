import { Tags } from "lucide-react";
import { PanelHeader } from "../PanelHeader";
import type { TagsPanelProps } from "./types";

export function LeftSidebarTagsPanel(props: TagsPanelProps) {
  return (
    <section className="panel">
      <PanelHeader icon={<Tags size={15} />} title="标签" />
      <button className={props.tagFilter === "" ? "filter-chip active" : "filter-chip"} onClick={() => props.setTagFilter("")}>
        全部
      </button>
      {props.tags.map((tag) => (
        <button className={props.tagFilter === tag.tag ? "filter-chip active" : "filter-chip"} key={tag.tag} onClick={() => props.setTagFilter(tag.tag)}>
          <span>{tag.tag}</span>
          <small>{tag.count}</small>
        </button>
      ))}
    </section>
  );
}
