import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { jobsApi } from "../api";
import { activeJobsForRoot, isActiveJob } from "../utils/jobModel";
import type { CanonicalJob } from "../models";

export type UseJobsOptions = {
  unlocked: boolean;
  selectedRootId: string;
  onCompletionRefresh: () => Promise<void>;
  onError: (message: string) => void;
};

export function useJobs({ unlocked, selectedRootId, onCompletionRefresh, onError }: UseJobsOptions) {
  const [jobs, setJobs] = useState<CanonicalJob[]>([]);
  const jobSnapshotRef = useRef<CanonicalJob[]>([]);
  const jobStatusRef = useRef<Record<string, CanonicalJob["status"]>>({});
  const refreshAfterCompletionRef = useRef(false);
  const snapshotEpochRef = useRef(0);
  const completionRefreshRef = useRef(onCompletionRefresh);
  const errorRef = useRef(onError);

  useEffect(() => {
    completionRefreshRef.current = onCompletionRefresh;
  }, [onCompletionRefresh]);

  useEffect(() => {
    errorRef.current = onError;
  }, [onError]);

  const applyJobs = useCallback(async (nextJobs: CanonicalJob[]) => {
    const mergedJobs = preserveTerminalSnapshots(jobSnapshotRef.current, nextJobs);
    const previousStatuses = jobStatusRef.current;
    const completedSinceLastSnapshot = mergedJobs.some((job) => {
      const previousStatus = previousStatuses[job.job_id];
      return previousStatus && isActiveJob({ status: previousStatus }) && !isActiveJob(job);
    });
    const currentIds = new Set(mergedJobs.map((job) => job.job_id));
    const activeJobDisappeared = Object.entries(previousStatuses).some(
      ([jobId, status]) => isActiveJob({ status }) && !currentIds.has(jobId),
    );

    jobSnapshotRef.current = mergedJobs;
    jobStatusRef.current = Object.fromEntries(mergedJobs.map((job) => [job.job_id, job.status]));
    setJobs(mergedJobs);
    const hasActiveJobs = mergedJobs.some(isActiveJob);
    if (completedSinceLastSnapshot || activeJobDisappeared) {
      refreshAfterCompletionRef.current = false;
      await completionRefreshRef.current();
    } else if (hasActiveJobs) {
      refreshAfterCompletionRef.current = true;
    } else if (refreshAfterCompletionRef.current) {
      refreshAfterCompletionRef.current = false;
      await completionRefreshRef.current();
    }
  }, []);

  const refreshJobsOnly = useCallback(async () => {
    const requestEpoch = ++snapshotEpochRef.current;
    try {
      const nextJobs = await jobsApi.listJobs({ limit: 200 });
      if (requestEpoch === snapshotEpochRef.current) await applyJobs(nextJobs);
    } catch (err) {
      if (requestEpoch === snapshotEpochRef.current) {
        errorRef.current(err instanceof Error ? err.message : "任务进度刷新失败");
      }
    }
  }, [applyJobs]);

  const triggerJobRefresh = useCallback(() => {
    void refreshJobsOnly();
  }, [refreshJobsOnly]);

  const cancelJob = useCallback(
    async (jobId: string) => {
      try {
        await jobsApi.cancelJob(jobId);
        await refreshJobsOnly();
      } catch (err) {
        errorRef.current(err instanceof Error ? err.message : "取消任务失败");
      }
    },
    [refreshJobsOnly],
  );

  const pauseJob = useCallback(
    async (jobId: string) => {
      try {
        await jobsApi.pauseJob(jobId);
        await refreshJobsOnly();
      } catch (err) {
        errorRef.current(err instanceof Error ? err.message : "暂停任务失败");
      }
    },
    [refreshJobsOnly],
  );

  const resumeJob = useCallback(
    async (jobId: string) => {
      try {
        await jobsApi.resumeJob(jobId);
        await refreshJobsOnly();
      } catch (err) {
        errorRef.current(err instanceof Error ? err.message : "继续任务失败");
      }
    },
    [refreshJobsOnly],
  );

  useEffect(() => {
    if (!unlocked) {
      snapshotEpochRef.current += 1;
      jobSnapshotRef.current = [];
      jobStatusRef.current = {};
      refreshAfterCompletionRef.current = false;
      setJobs([]);
      return;
    }
    let cancelled = false;
    let inFlight = false;
    let fallbackTimer: number | null = null;
    let reconcileTimer: number | null = null;
    let source: EventSource | null = null;

    async function pollJobs() {
      if (inFlight) return;
      inFlight = true;
      const requestEpoch = ++snapshotEpochRef.current;
      try {
        const nextJobs = await jobsApi.listJobs({ limit: 200 });
        if (!cancelled && requestEpoch === snapshotEpochRef.current) await applyJobs(nextJobs);
      } catch (err) {
        if (!cancelled && requestEpoch === snapshotEpochRef.current) {
          errorRef.current(err instanceof Error ? err.message : "任务进度刷新失败");
        }
      } finally {
        inFlight = false;
      }
    }

    function startFallbackPolling() {
      if (fallbackTimer !== null) return;
      void pollJobs();
      fallbackTimer = window.setInterval(() => void pollJobs(), 1500);
    }

    if ("EventSource" in window) {
      source = new EventSource(jobsApi.jobEventsUrl());
      source.addEventListener("jobs", (event) => {
        try {
          const parsed: unknown = JSON.parse((event as MessageEvent).data);
          if (!Array.isArray(parsed)) throw new Error("Job progress payload must be an array");
          snapshotEpochRef.current += 1;
          void applyJobs(parsed as CanonicalJob[]).catch((err: unknown) => {
            if (!cancelled) errorRef.current(err instanceof Error ? err.message : "任务完成刷新失败");
          });
        } catch (err) {
          if (!cancelled) errorRef.current(err instanceof Error ? err.message : "任务进度解析失败");
        }
      });
      source.onerror = () => {
        source?.close();
        source = null;
        startFallbackPolling();
      };
    } else {
      startFallbackPolling();
    }

    void pollJobs();
    reconcileTimer = window.setInterval(() => {
      if (Object.values(jobStatusRef.current).some((status) => isActiveJob({ status }))) {
        void pollJobs();
      }
    }, 3000);
    return () => {
      cancelled = true;
      snapshotEpochRef.current += 1;
      source?.close();
      if (fallbackTimer !== null) window.clearInterval(fallbackTimer);
      if (reconcileTimer !== null) window.clearInterval(reconcileTimer);
    };
  }, [applyJobs, unlocked]);

  const activeJobs = useMemo(() => jobs.filter(isActiveJob), [jobs]);
  const scopedActiveJobs = useMemo(() => activeJobsForRoot(jobs, selectedRootId), [jobs, selectedRootId]);

  return {
    jobs,
    activeJobs,
    scopedActiveJobs,
    hasProgressJobs: activeJobs.length > 0,
    refreshJobsOnly,
    triggerJobRefresh,
    cancelJob,
    pauseJob,
    resumeJob,
  };
}

function preserveTerminalSnapshots(currentJobs: CanonicalJob[], incomingJobs: CanonicalJob[]): CanonicalJob[] {
  const currentById = new Map(currentJobs.map((job) => [job.job_id, job]));
  return incomingJobs.map((incoming) => {
    const current = currentById.get(incoming.job_id);
    if (current && !isActiveJob(current) && isActiveJob(incoming)) return current;
    return incoming;
  });
}
