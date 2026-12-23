import { Sparkles } from "lucide-react";
import { CollectionCreator } from "../CollectionCreator";
import { PanelHeader } from "../PanelHeader";
import type { CollectionsPanelProps } from "./types";

export function LeftSidebarCollectionsPanel(props: CollectionsPanelProps) {
  return (
    <section className="panel">
      <PanelHeader icon={<Sparkles size={15} />} title="收藏集" />
      <CollectionCreator refresh={props.refreshAll} />
      {props.collections.map((collection) => (
        <div className="collection-row" key={collection.collection_id}>
          <span>{collection.name}</span>
          <small>{collection.count}</small>
        </div>
      ))}
    </section>
  );
}
