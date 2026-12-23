import { useCallback, useEffect, useMemo, useState } from "react";

export function useImageClusterSelection(runId?: string | null) {
  const [selectedGroupIds, setSelectedGroupIds] = useState<string[]>([]);

  useEffect(() => {
    setSelectedGroupIds([]);
  }, [runId]);

  const selectedGroupIdSet = useMemo(() => new Set(selectedGroupIds), [selectedGroupIds]);

  const toggleGroup = useCallback((groupId: string) => {
    setSelectedGroupIds((current) =>
      current.includes(groupId) ? current.filter((item) => item !== groupId) : [...current, groupId],
    );
  }, []);

  const selectVisible = useCallback((groupIds: string[]) => {
    setSelectedGroupIds(Array.from(new Set(groupIds.filter(Boolean))));
  }, []);

  const clearSelection = useCallback(() => {
    setSelectedGroupIds([]);
  }, []);

  return {
    selectedGroupIds,
    selectedGroupIdSet,
    toggleGroup,
    selectVisible,
    clearSelection,
  };
}
