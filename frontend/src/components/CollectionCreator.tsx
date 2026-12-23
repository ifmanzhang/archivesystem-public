import { useState } from "react";
import { Plus } from "lucide-react";
import { searchApi } from "../api";

export function CollectionCreator({ refresh }: { refresh: () => void }) {
  const [name, setName] = useState("");

  async function create() {
    if (!name.trim()) return;
    await searchApi.createCollection(name.trim());
    setName("");
    refresh();
  }

  return (
    <div className="collection-form">
      <input value={name} onChange={(event) => setName(event.target.value)} placeholder="新收藏集" />
      <button title="创建收藏集" onClick={create}>
        <Plus size={14} />
      </button>
    </div>
  );
}
