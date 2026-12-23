import { useCallback, useEffect, useState } from "react";
import { imageClustersApi } from "../api";
import type { ImageClusterExplanation } from "../models";

export function useImageClusterExplanation(runId?: string | null) {
  const [cache, setCache] = useState<Record<string, ImageClusterExplanation>>({});
  const [loadingGroupId, setLoadingGroupId] = useState<string | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setCache({});
    setLoadingGroupId(null);
    setError("");
  }, [runId]);

  const loadExplanation = useCallback(
    async (groupId: string) => {
      if (!runId) {
        setError("当前聚类结果还没有可解释的 run id。");
        return null;
      }
      if (cache[groupId]) return cache[groupId];
      setLoadingGroupId(groupId);
      setError("");
      try {
        const explanation = await imageClustersApi.getGroupExplanation(runId, groupId);
        setCache((current) => ({ ...current, [groupId]: explanation }));
        return explanation;
      } catch (err) {
        const message = err instanceof Error ? err.message : "加载相似解释失败";
        setError(message);
        return null;
      } finally {
        setLoadingGroupId(null);
      }
    },
    [cache, runId],
  );

  return {
    explanations: cache,
    loadingGroupId,
    error,
    loadExplanation,
  };
}
