import { useCallback, useState } from "react";
import { imageClustersApi } from "../api";
import type {
  ImageClusterActionBatch,
  ImageClusterDecision,
  ImageClusterSaveCollectionPayload,
  ImageClusterTagGroupPayload,
} from "../models";

type UseImageClusterActionsOptions = {
  runId?: string | null;
  onCompleted?: () => Promise<unknown> | unknown;
};

export function useImageClusterActions({ runId, onCompleted }: UseImageClusterActionsOptions) {
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [actionError, setActionError] = useState("");
  const [lastAction, setLastAction] = useState<ImageClusterActionBatch | null>(null);

  const complete = useCallback(
    async <T,>(label: string, action: () => Promise<T>) => {
      if (!runId) {
        setActionError("当前聚类结果还没有可整理的 run id。");
        return null;
      }
      setBusyAction(label);
      setActionError("");
      try {
        const result = await action();
        await onCompleted?.();
        return result;
      } catch (err) {
        const message = err instanceof Error ? err.message : "聚类整理操作失败";
        setActionError(message);
        return null;
      } finally {
        setBusyAction(null);
      }
    },
    [onCompleted, runId],
  );

  const setGroupDecision = useCallback(
    (groupId: string, decision: ImageClusterDecision, payload: Record<string, unknown> = {}) =>
      complete(`decision:${decision}`, () => imageClustersApi.setGroupDecision(runId!, groupId, decision, payload)),
    [complete, runId],
  );

  const bulkDecision = useCallback(
    (groupIds: string[], decision: ImageClusterDecision, payload: Record<string, unknown> = {}) =>
      complete(`bulk:${decision}`, async () => {
        const result = await imageClustersApi.bulkGroupDecisions(runId!, groupIds, decision, payload);
        setLastAction(result);
        return result;
      }),
    [complete, runId],
  );

  const saveGroupCollection = useCallback(
    (groupId: string, payload: ImageClusterSaveCollectionPayload) =>
      complete("save_collection", async () => {
        const result = await imageClustersApi.saveGroupCollection(runId!, groupId, payload);
        setLastAction(result);
        return result;
      }),
    [complete, runId],
  );

  const tagGroup = useCallback(
    (groupId: string, payload: ImageClusterTagGroupPayload) =>
      complete(`tag:${payload.mode}`, async () => {
        const result = await imageClustersApi.tagGroup(runId!, groupId, payload);
        setLastAction(result);
        return result;
      }),
    [complete, runId],
  );

  return {
    busyAction,
    actionError,
    lastAction,
    setActionError,
    clearLastAction: () => setLastAction(null),
    ignoreGroup: (groupId: string) => setGroupDecision(groupId, "ignore"),
    unignoreGroup: (groupId: string) => setGroupDecision(groupId, "unignore"),
    fixGroup: (groupId: string) => setGroupDecision(groupId, "fix"),
    unfixGroup: (groupId: string) => setGroupDecision(groupId, "unfix"),
    reviewGroup: (groupId: string) => setGroupDecision(groupId, "review"),
    unreviewGroup: (groupId: string) => setGroupDecision(groupId, "unreview"),
    bulkDecision,
    saveGroupCollection,
    tagGroup,
  };
}
