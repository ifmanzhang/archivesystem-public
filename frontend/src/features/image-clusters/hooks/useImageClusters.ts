import { useCallback, useEffect, useRef } from "react";
import { jobsApi } from "../../jobs/api";
import type { Asset } from "../../../types";
import { imageClustersApi } from "../api";
import type {
  ImageClusterLargeScopePolicy,
  ImageClusterMissingVectorPolicy,
  ImageClusterTightness,
} from "../models";
import {
  LARGE_SCOPE_CONFIRMATION_LIMIT,
  estimateCandidateImageCount,
  estimateMissingVectorCount,
  resolveClusterPolicies,
} from "./useImageClusterPayload";
import type {
  EffectiveClusterPolicies,
  ImageClusterScopeQueryParams,
  ViewMode,
} from "./useImageClusterPayload";
import { useImageClusterRequestPayload } from "./useImageClusterRequestPayload";
import { useImageClusterRuntimeState } from "./useImageClusterRuntimeState";
import { useImageClusterSimilaritySettings } from "./useImageClusterSimilaritySettings";

export type { ImageClusterDecisionDialog } from "./useImageClusterRuntimeState";

export type ImageClusterCenterMode = "grid" | "cluster";
export type ImageClusterCenterModeSetter = (mode: ImageClusterCenterMode) => void;

type UseImageClustersOptions = {
  isLibraryWorkspace: boolean;
  selectedRootId: string;
  selectedFolderPath: string;
  viewMode: ViewMode;
  visibleAssets: Asset[];
  totalAssets: number;
  assetQueryParams: (page?: number) => ImageClusterScopeQueryParams;
  setCenterMode: ImageClusterCenterModeSetter;
  setError: (message: string) => void;
  triggerJobRefresh: () => void;
};

const ACTIVE_JOB_STATUSES = new Set(["created", "running", "pausing", "paused", "cancelling"]);

export function useImageClusters({
  isLibraryWorkspace,
  selectedRootId,
  selectedFolderPath,
  viewMode,
  visibleAssets,
  totalAssets,
  assetQueryParams,
  setCenterMode,
  setError,
  triggerJobRefresh,
}: UseImageClustersOptions) {
  const pollTimerRef = useRef<number | null>(null);
  const lifecycleGenerationRef = useRef(0);
  const clearPollTimer = useCallback(() => {
    if (pollTimerRef.current !== null) {
      window.clearTimeout(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);
  const invalidateClusterLifecycle = useCallback(() => {
    lifecycleGenerationRef.current += 1;
    return lifecycleGenerationRef.current;
  }, []);
  const beginClusterLifecycle = useCallback(() => {
    const generation = invalidateClusterLifecycle();
    clearPollTimer();
    return generation;
  }, [clearPollTimer, invalidateClusterLifecycle]);
  const isCurrentClusterLifecycle = useCallback(
    (generation: number) => lifecycleGenerationRef.current === generation,
    [],
  );
  const {
    clusterSimilarityPreset,
    clusterSimilarityWeights,
    setClusterSimilarityPreset,
    setClusterSimilarityWeights,
  } = useImageClusterSimilaritySettings();
  const {
    clusterBusy,
    setClusterBusy,
    clusterJob,
    setClusterJob,
    clusterResult,
    setClusterResult,
    clusterTightness,
    setClusterTightness,
    selectedClusterId,
    setSelectedClusterId,
    expandedClusterIds,
    setExpandedClusterIds,
    clusterPages,
    setClusterPages,
    singletonPage,
    setSingletonPage,
    clusterError,
    setClusterError,
    clusterDecisionDialog,
    setClusterDecisionDialog,
    clusterJobRef,
    clusterResultRef,
    pendingClusterRequestRef,
    lastResolvedClusterPoliciesRef,
    resetClusterPages,
    clearClusterResult: clearClusterRuntimeState,
  } = useImageClusterRuntimeState(clearPollTimer);
  const clearClusterResult = useCallback(() => {
    invalidateClusterLifecycle();
    clearClusterRuntimeState();
  }, [clearClusterRuntimeState, invalidateClusterLifecycle]);
  const { scopeKey, payloadForTightness } = useImageClusterRequestPayload({
    selectedRootId,
    selectedFolderPath,
    viewMode,
    visibleAssets,
    assetQueryParams,
    clusterSimilarityPreset,
    clusterSimilarityWeights,
  });

  const refreshClusterJobForGeneration = useCallback(
    async (jobId: string, generation: number) => {
      const result = await imageClustersApi.getJob(jobId);
      if (!isCurrentClusterLifecycle(generation)) return result;
      setClusterResult(result);
      setClusterBusy(ACTIVE_JOB_STATUSES.has(result.job.status));
      if (!ACTIVE_JOB_STATUSES.has(result.job.status)) {
        clearPollTimer();
      }
      if (result.job.status === "failed") {
        const message = result.job.error_message || "聚类分析失败，请重新分析。";
        setClusterError(message);
        setError(message);
      } else {
        setClusterError("");
        setError("");
      }
      return result;
    },
    [clearPollTimer, isCurrentClusterLifecycle, setClusterResult, setError],
  );

  const refreshClusterJob = useCallback(
    (jobId: string) => refreshClusterJobForGeneration(jobId, lifecycleGenerationRef.current),
    [refreshClusterJobForGeneration],
  );

  const schedulePoll = useCallback(
    (jobId: string, generation: number) => {
      if (!isCurrentClusterLifecycle(generation)) return;
      clearPollTimer();
      const timerId = window.setTimeout(async () => {
        if (pollTimerRef.current === timerId) {
          pollTimerRef.current = null;
        }
        if (!isCurrentClusterLifecycle(generation)) return;
        try {
          const result = await refreshClusterJobForGeneration(jobId, generation);
          if (isCurrentClusterLifecycle(generation) && ACTIVE_JOB_STATUSES.has(result.job.status)) {
            schedulePoll(jobId, generation);
          }
        } catch (err) {
          if (!isCurrentClusterLifecycle(generation)) return;
          const message = err instanceof Error ? err.message : "聚类任务刷新失败";
          setClusterBusy(false);
          setClusterError(message);
          setError(message);
        }
      }, 1000);
      pollTimerRef.current = timerId;
    },
    [clearPollTimer, isCurrentClusterLifecycle, refreshClusterJobForGeneration, setError],
  );

  const runClusterAnalysis = useCallback(
    async (tightness: ImageClusterTightness, policies: EffectiveClusterPolicies = {}) => {
      if (!isLibraryWorkspace || !selectedRootId) {
        setError("请先选择一个图库范围");
        return null;
      }
      const generation = beginClusterLifecycle();
      setClusterBusy(true);
      setClusterError("");
      setError("");
      setClusterDecisionDialog(null);
      pendingClusterRequestRef.current = null;
      const resolvedPolicies = resolveClusterPolicies(policies);
      try {
        const job = await imageClustersApi.createJob(payloadForTightness(tightness, resolvedPolicies));
        if (!isCurrentClusterLifecycle(generation)) return job;
        lastResolvedClusterPoliciesRef.current = resolvedPolicies;
        setClusterTightness(tightness);
        setClusterJob(job);
        setClusterResult(null);
        resetClusterPages();
        setCenterMode("cluster");
        triggerJobRefresh();
        if (ACTIVE_JOB_STATUSES.has(job.status)) {
          schedulePoll(job.job_id, generation);
        } else {
          await refreshClusterJobForGeneration(job.job_id, generation);
        }
        return job;
      } catch (err) {
        if (!isCurrentClusterLifecycle(generation)) return null;
        const message = err instanceof Error ? err.message : "聚类任务创建失败";
        setClusterBusy(false);
        setClusterError(message);
        setError(message);
        return null;
      }
    },
    [
      beginClusterLifecycle,
      isLibraryWorkspace,
      isCurrentClusterLifecycle,
      payloadForTightness,
      refreshClusterJobForGeneration,
      resetClusterPages,
      schedulePoll,
      selectedRootId,
      setCenterMode,
      setError,
      triggerJobRefresh,
    ],
  );

  const requestClusterAnalysis = useCallback(
    async (tightness: ImageClusterTightness, policies: EffectiveClusterPolicies = {}) => {
      if (!isLibraryWorkspace || !selectedRootId) {
        setError("请先选择一个图库范围");
        return null;
      }
      const missingVectors = estimateMissingVectorCount(clusterResultRef.current, clusterJobRef.current, visibleAssets);
      if (!policies.missing_vector_policy && missingVectors > 0) {
        pendingClusterRequestRef.current = { tightness, policies };
        setClusterDecisionDialog({
          kind: "missing_vectors",
          tightness,
          missingVectors,
          totalImages: estimateCandidateImageCount(viewMode, visibleAssets, totalAssets),
        });
        return null;
      }
      const candidateImages = estimateCandidateImageCount(viewMode, visibleAssets, totalAssets);
      if (!policies.large_scope_policy && candidateImages > LARGE_SCOPE_CONFIRMATION_LIMIT) {
        pendingClusterRequestRef.current = { tightness, policies };
        setClusterDecisionDialog({ kind: "large_scope", tightness, totalImages: candidateImages });
        return null;
      }
      return runClusterAnalysis(tightness, policies);
    },
    [isLibraryWorkspace, runClusterAnalysis, selectedRootId, setError, totalAssets, viewMode, visibleAssets],
  );

  const startClusterAnalysis = useCallback(
    async (tightness: ImageClusterTightness = clusterTightness) => {
      return requestClusterAnalysis(tightness);
    },
    [clusterTightness, requestClusterAnalysis],
  );

  const setClusterTightnessAndRestart = useCallback(
    async (tightness: ImageClusterTightness) => {
      await runClusterAnalysis(tightness, lastResolvedClusterPoliciesRef.current);
    },
    [runClusterAnalysis],
  );

  const refreshClusterAnalysis = useCallback(
    async (tightness: ImageClusterTightness = clusterTightness) => {
      return runClusterAnalysis(tightness, lastResolvedClusterPoliciesRef.current);
    },
    [clusterTightness, runClusterAnalysis],
  );

  const loadClusterPage = useCallback(
    async (clusterId: string, page = 1, pageSize = 80) => {
      const currentJob = clusterJobRef.current;
      if (!currentJob?.job_id) return null;
      const generation = lifecycleGenerationRef.current;
      try {
        const groupPage = await imageClustersApi.getGroup(currentJob.job_id, clusterId, page, pageSize);
        if (!isCurrentClusterLifecycle(generation)) return groupPage;
        setClusterPages((current) => ({ ...current, [clusterId]: groupPage }));
        setClusterError("");
        setError("");
        return groupPage;
      } catch (err) {
        if (!isCurrentClusterLifecycle(generation)) return null;
        const message = err instanceof Error ? err.message : "加载聚类分页失败";
        setClusterError(message);
        setError(message);
        return null;
      }
    },
    [isCurrentClusterLifecycle, setError],
  );

  const loadSingletonPage = useCallback(
    async (page = 1, pageSize = 80) => {
      const currentJob = clusterJobRef.current;
      if (!currentJob?.job_id) return null;
      const generation = lifecycleGenerationRef.current;
      try {
        const groupPage = await imageClustersApi.getSingletons(currentJob.job_id, page, pageSize);
        if (!isCurrentClusterLifecycle(generation)) return groupPage;
        setSingletonPage(groupPage);
        setClusterError("");
        setError("");
        return groupPage;
      } catch (err) {
        if (!isCurrentClusterLifecycle(generation)) return null;
        const message = err instanceof Error ? err.message : "加载未成簇分页失败";
        setClusterError(message);
        setError(message);
        return null;
      }
    },
    [isCurrentClusterLifecycle, setError],
  );

  const toggleClusterExpanded = useCallback((clusterId: string) => {
    setExpandedClusterIds((current) =>
      current.includes(clusterId) ? current.filter((item) => item !== clusterId) : [...current, clusterId],
    );
  }, []);

  const openClusterGraph = useCallback(() => {
    setCenterMode("cluster");
  }, [setCenterMode]);

  const openOrStartClusterGraph = useCallback(async () => {
    if (clusterResultRef.current || clusterJobRef.current) {
      setCenterMode("cluster");
      return clusterJobRef.current;
    }
    return startClusterAnalysis();
  }, [setCenterMode, startClusterAnalysis]);

  const backfillMissingVectorsForCurrentScope = useCallback(async () => {
    if (!selectedRootId) {
      setError("请先选择一个图库范围");
      return;
    }
    const generation = lifecycleGenerationRef.current;
    try {
      const priorityIds = viewMode === "search" ? visibleAssets.map((asset) => asset.asset_id) : [];
      await jobsApi.backfillEmbeddings(selectedRootId, selectedFolderPath, priorityIds);
      if (!isCurrentClusterLifecycle(generation)) return;
      setError("");
      triggerJobRefresh();
    } catch (err) {
      if (!isCurrentClusterLifecycle(generation)) return;
      setError(err instanceof Error ? err.message : "生成缺失向量失败");
    }
  }, [isCurrentClusterLifecycle, selectedFolderPath, selectedRootId, setError, triggerJobRefresh, viewMode, visibleAssets]);

  const resolveMissingVectorDecision = useCallback(
    async (policy: ImageClusterMissingVectorPolicy) => {
      const pending = pendingClusterRequestRef.current;
      setClusterDecisionDialog(null);
      if (!pending || policy === "cancel") {
        pendingClusterRequestRef.current = null;
        return null;
      }
      if (policy === "generate") {
        pendingClusterRequestRef.current = null;
        await backfillMissingVectorsForCurrentScope();
        return null;
      }
      return requestClusterAnalysis(pending.tightness, { ...pending.policies, missing_vector_policy: "skip" });
    },
    [backfillMissingVectorsForCurrentScope, requestClusterAnalysis],
  );

  const resolveLargeScopeDecision = useCallback(
    async (policy: ImageClusterLargeScopePolicy) => {
      const pending = pendingClusterRequestRef.current;
      setClusterDecisionDialog(null);
      if (!pending || policy === "cancel") {
        pendingClusterRequestRef.current = null;
        return null;
      }
      return requestClusterAnalysis(pending.tightness, { ...pending.policies, large_scope_policy: policy });
    },
    [requestClusterAnalysis],
  );

  const cancelClusterDecision = useCallback(() => {
    pendingClusterRequestRef.current = null;
    setClusterDecisionDialog(null);
  }, []);

  const previousScopeKey = useRef(scopeKey);
  useEffect(() => {
    if (previousScopeKey.current && previousScopeKey.current !== scopeKey) {
      clearClusterResult();
      setCenterMode("grid");
    }
    previousScopeKey.current = scopeKey;
  }, [clearClusterResult, scopeKey, setCenterMode]);

  useEffect(
    () => () => {
      invalidateClusterLifecycle();
      clearPollTimer();
    },
    [clearPollTimer, invalidateClusterLifecycle],
  );

  return {
    clusterBusy,
    clusterJob,
    clusterResult,
    clusterTightness,
    clusterSimilarityPreset,
    clusterSimilarityWeights,
    setClusterSimilarityPreset,
    setClusterSimilarityWeights,
    selectedClusterId,
    setSelectedClusterId,
    expandedClusterIds,
    clusterPages,
    singletonPage,
    clusterError,
    clusterDecisionDialog,
    startClusterAnalysis,
    refreshClusterAnalysis,
    refreshClusterJob,
    loadClusterPage,
    loadSingletonPage,
    setClusterTightnessAndRestart,
    clearClusterResult,
    openClusterGraph,
    openOrStartClusterGraph,
    toggleClusterExpanded,
    backfillMissingVectorsForCurrentScope,
    resolveMissingVectorDecision,
    resolveLargeScopeDecision,
    cancelClusterDecision,
  };
}

export type ImageClustersController = ReturnType<typeof useImageClusters>;
