import { useCallback, useRef, useState } from "react";
import type {
  ImageClusterGroupPage,
  ImageClusterJob,
  ImageClusterResult,
  ImageClusterTightness,
} from "../models";
import type { EffectiveClusterPolicies, ResolvedClusterPolicies } from "./useImageClusterPayload";
import { DEFAULT_CLUSTER_POLICIES } from "./useImageClusterPayload";

export type PendingClusterRequest = {
  tightness: ImageClusterTightness;
  policies: EffectiveClusterPolicies;
};

export type ImageClusterDecisionDialog =
  | {
      kind: "missing_vectors";
      tightness: ImageClusterTightness;
      missingVectors: number;
      totalImages: number;
    }
  | {
      kind: "large_scope";
      tightness: ImageClusterTightness;
      totalImages: number;
    };

export function useImageClusterRuntimeState(clearPollTimer: () => void) {
  const [clusterBusy, setClusterBusy] = useState(false);
  const [clusterJob, setClusterJobValue] = useState<ImageClusterJob | null>(null);
  const [clusterResult, setClusterResultValue] = useState<ImageClusterResult | null>(null);
  const [clusterTightness, setClusterTightness] = useState<ImageClusterTightness>("standard");
  const [selectedClusterId, setSelectedClusterId] = useState<string | null>(null);
  const [expandedClusterIds, setExpandedClusterIds] = useState<string[]>([]);
  const [clusterPages, setClusterPages] = useState<Record<string, ImageClusterGroupPage>>({});
  const [singletonPage, setSingletonPage] = useState<ImageClusterGroupPage | null>(null);
  const [clusterError, setClusterError] = useState("");
  const [clusterDecisionDialog, setClusterDecisionDialog] = useState<ImageClusterDecisionDialog | null>(null);
  const clusterJobRef = useRef<ImageClusterJob | null>(null);
  const clusterResultRef = useRef<ImageClusterResult | null>(null);
  const pendingClusterRequestRef = useRef<PendingClusterRequest | null>(null);
  const lastResolvedClusterPoliciesRef = useRef<ResolvedClusterPolicies>(DEFAULT_CLUSTER_POLICIES);

  const setClusterJob = useCallback((job: ImageClusterJob | null) => {
    clusterJobRef.current = job;
    setClusterJobValue(job);
  }, []);

  const setClusterResult = useCallback(
    (result: ImageClusterResult | null) => {
      clusterResultRef.current = result;
      setClusterResultValue(result);
      if (result) {
        setClusterJob(result.job);
      }
    },
    [setClusterJob],
  );

  const resetClusterPages = useCallback(() => {
    setSelectedClusterId(null);
    setExpandedClusterIds([]);
    setClusterPages({});
    setSingletonPage(null);
  }, []);

  const clearClusterResult = useCallback(() => {
    clearPollTimer();
    setClusterBusy(false);
    setClusterJob(null);
    setClusterResult(null);
    resetClusterPages();
    setClusterError("");
    setClusterDecisionDialog(null);
    pendingClusterRequestRef.current = null;
    lastResolvedClusterPoliciesRef.current = DEFAULT_CLUSTER_POLICIES;
  }, [clearPollTimer, resetClusterPages, setClusterJob, setClusterResult]);

  return {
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
    clearClusterResult,
  };
}
