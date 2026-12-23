import { useCallback, useEffect, useRef, useState } from "react";
import { isActiveJob, type CanonicalJob } from "../../jobs";
import { storageApi } from "../api/storage";
import type { StorageHealth, StorageSummary } from "../models";

export const VIDEO_PROXY_CACHE_WARNING_BYTES = 10 * 1024 ** 3;
export const VIDEO_PROXY_CACHE_RESET_BYTES = 8 * 1024 ** 3;
export const VIDEO_PROXY_CACHE_IDLE_CHECK_MS = 5 * 60 * 1000;
export const VIDEO_PROXY_CACHE_ACTIVE_CHECK_MS = 60 * 1000;

const SNOOZE_KEY = "archivesystem.videoProxyCacheWarning.snoozeDate";

export type VideoProxyCacheSnapshot = {
  totalBytes: number;
  persistentBytes: number;
  tempBytes: number;
  legacyBytes: number;
};

export type VideoProxyCacheWarningOptions = {
  unlocked: boolean;
  jobs: CanonicalJob[];
  onOpenStorage: () => void;
};

function localDateKey(date = new Date()) {
  const month = `${date.getMonth() + 1}`.padStart(2, "0");
  const day = `${date.getDate()}`.padStart(2, "0");
  return `${date.getFullYear()}-${month}-${day}`;
}

function readSnoozedToday() {
  try {
    return window.localStorage.getItem(SNOOZE_KEY) === localDateKey();
  } catch {
    return false;
  }
}

function writeSnoozedToday() {
  try {
    window.localStorage.setItem(SNOOZE_KEY, localDateKey());
  } catch {
    // Storage may be unavailable in privacy-restricted WebViews.
  }
}

function clearSnooze() {
  try {
    window.localStorage.removeItem(SNOOZE_KEY);
  } catch {
    // Ignore unavailable storage.
  }
}

function isVideoProxyJob(job: CanonicalJob) {
  return job.job_kind === "video" && job.phase.includes("video_proxy");
}

export function videoProxyCacheSnapshot(summary: StorageSummary | null, health: StorageHealth | null): VideoProxyCacheSnapshot {
  const persistentBytes = Number(summary?.artifacts.video_proxies?.bytes || 0);
  const tempBytes = Number(health?.orphan_temp_video_proxy_bytes || 0);
  const legacyBytes = Number(health?.legacy_video_proxy_bytes || 0);
  return {
    totalBytes: persistentBytes + tempBytes + legacyBytes,
    persistentBytes,
    tempBytes,
    legacyBytes,
  };
}

export function useVideoProxyCacheWarning({ unlocked, jobs, onOpenStorage }: VideoProxyCacheWarningOptions) {
  const [snapshot, setSnapshot] = useState<VideoProxyCacheSnapshot | null>(null);
  const [visible, setVisible] = useState(false);
  const dismissedThisSessionRef = useRef(false);
  const inFlightRef = useRef(false);
  const previousJobsRef = useRef<Record<string, { status: CanonicalJob["status"]; wasVideoProxy: boolean }>>({});

  const applySnapshot = useCallback((nextSnapshot: VideoProxyCacheSnapshot) => {
    setSnapshot(nextSnapshot);
    if (nextSnapshot.totalBytes <= VIDEO_PROXY_CACHE_RESET_BYTES) {
      dismissedThisSessionRef.current = false;
      clearSnooze();
      setVisible(false);
      return;
    }
    if (nextSnapshot.totalBytes >= VIDEO_PROXY_CACHE_WARNING_BYTES && !dismissedThisSessionRef.current && !readSnoozedToday()) {
      setVisible(true);
    }
  }, []);

  const checkNow = useCallback(
    async (_reason = "manual") => {
      if (!unlocked || inFlightRef.current) return;
      inFlightRef.current = true;
      try {
        const [summary, health] = await Promise.all([storageApi.storageSummary(), storageApi.storageHealth()]);
        applySnapshot(videoProxyCacheSnapshot(summary, health));
      } catch {
        // Background cache checks must not interrupt the workspace.
      } finally {
        inFlightRef.current = false;
      }
    },
    [applySnapshot, unlocked],
  );

  useEffect(() => {
    if (!unlocked) {
      setVisible(false);
      setSnapshot(null);
      return;
    }
    void checkNow("startup");
    const timer = window.setInterval(() => void checkNow("idle"), VIDEO_PROXY_CACHE_IDLE_CHECK_MS);
    return () => window.clearInterval(timer);
  }, [checkNow, unlocked]);

  const activeVideoProxyJob = jobs.some((job) => isActiveJob(job) && isVideoProxyJob(job));

  useEffect(() => {
    if (!unlocked || !activeVideoProxyJob) return;
    const timer = window.setInterval(() => void checkNow("active-video-proxy"), VIDEO_PROXY_CACHE_ACTIVE_CHECK_MS);
    return () => window.clearInterval(timer);
  }, [activeVideoProxyJob, checkNow, unlocked]);

  useEffect(() => {
    const previous = previousJobsRef.current;
    const currentJobIds = new Set(jobs.map((job) => job.job_id));
    const completedVideoProxyJob = jobs.some((job) => {
      const before = previous[job.job_id];
      return before?.wasVideoProxy && isActiveJob({ status: before.status }) && !isActiveJob(job);
    }) ||
      Object.entries(previous).some(
        ([jobId, before]) => before.wasVideoProxy && isActiveJob({ status: before.status }) && !currentJobIds.has(jobId),
      );
    previousJobsRef.current = Object.fromEntries(
      jobs.map((job) => [
        job.job_id,
        {
          status: job.status,
          wasVideoProxy: isVideoProxyJob(job) || Boolean(previous[job.job_id]?.wasVideoProxy),
        },
      ]),
    );
    if (completedVideoProxyJob) void checkNow("video-proxy-complete");
  }, [checkNow, jobs]);

  const dismiss = useCallback(() => {
    dismissedThisSessionRef.current = true;
    setVisible(false);
  }, []);

  const snoozeToday = useCallback(() => {
    writeSnoozedToday();
    setVisible(false);
  }, []);

  const openStorage = useCallback(() => {
    onOpenStorage();
    dismissedThisSessionRef.current = true;
    setVisible(false);
    void checkNow("open-storage");
  }, [checkNow, onOpenStorage]);

  return {
    warning: visible && snapshot ? snapshot : null,
    checkNow,
    dismiss,
    snoozeToday,
    openStorage,
  };
}
