import { useState } from "react";
import type { SortBy, SortDir } from "../utils/gallery";

export function useToolbarState() {
  const [query, setQuery] = useState("");
  const [retentionPercent, setRetentionPercent] = useState(40);
  const [thumbnailColumns, setThumbnailColumns] = useState(6);
  const [sortBy, setSortBy] = useState<SortBy>("shot_at");
  const [sortDir, setSortDir] = useState<SortDir>("desc");

  return {
    query,
    setQuery,
    retentionPercent,
    setRetentionPercent,
    thumbnailColumns,
    setThumbnailColumns,
    sortBy,
    setSortBy,
    sortDir,
    setSortDir,
  };
}
