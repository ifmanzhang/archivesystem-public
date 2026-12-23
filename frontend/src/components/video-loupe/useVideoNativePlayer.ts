import { useCallback, useEffect, useRef, useState } from "react";
import { mediaUrlsApi } from "../../api";
import { runtime, type NativePlayerStatus } from "../../runtime";
import type { Asset } from "../../types";

export type VideoLoupeTimeline = {
  inPointMs: number;
  outPointMs: number | null;
  hasPlaybackRange: boolean;
  durationMs: number;
  timelineEndMs: number;
  currentMs: number;
  inPointPercent: number;
  outPointPercent: number;
  currentPercent: number;
};

export function useVideoNativePlayer(asset: Asset) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const reverseTimerRef = useRef<number | null>(null);
  const [unsupported, setUnsupported] = useState(false);
  const [lutPreview, setLutPreview] = useState(true);
  const [nativeStatus, setNativeStatus] = useState<NativePlayerStatus | null>(null);
  const [nativeError, setNativeError] = useState("");
  const [isSeeking, setIsSeeking] = useState(false);
  const [reversePlaying, setReversePlaying] = useState(false);
  const [seekDraftMs, setSeekDraftMs] = useState(0);
  const [playerReloadToken, setPlayerReloadToken] = useState(0);
  const [rangeStopEnabled, setRangeStopEnabled] = useState(true);
  const rangeStopEnabledRef = useRef(true);

  const inPointMs = asset.start_ms ?? asset.keyframe_ms ?? 0;
  const outPointMs = asset.end_ms ?? null;
  const hasPlaybackRange = outPointMs !== null && outPointMs > inPointMs;
  const startSeconds = inPointMs ? Math.max(0, inPointMs / 1000) : 0;
  const videoSrc = `${mediaUrlsApi.videoStreamUrl(asset.asset_id)}${startSeconds ? `#t=${startSeconds.toFixed(3)}` : ""}`;
  const durationMs = Math.max(0, nativeStatus?.duration_ms || 0);
  const timelineEndMs = durationMs || Math.max(outPointMs || 0, inPointMs, 1);
  const currentMs = Math.min(
    timelineEndMs || Number.MAX_SAFE_INTEGER,
    Math.max(0, isSeeking ? seekDraftMs : (nativeStatus?.time_pos_ms ?? inPointMs)),
  );
  const inPointPercent = timelineEndMs ? Math.max(0, Math.min(100, (inPointMs / timelineEndMs) * 100)) : 0;
  const outPointPercent = timelineEndMs && outPointMs !== null ? Math.max(0, Math.min(100, (outPointMs / timelineEndMs) * 100)) : 0;
  const currentPercent = timelineEndMs ? Math.max(0, Math.min(100, (currentMs / timelineEndMs) * 100)) : 0;

  const stopReversePlayback = useCallback(() => {
    if (reverseTimerRef.current !== null) {
      window.clearInterval(reverseTimerRef.current);
      reverseTimerRef.current = null;
    }
    setReversePlaying(false);
  }, []);

  useEffect(() => {
    setUnsupported(false);
  }, [asset.asset_id]);

  useEffect(() => {
    setRangeStopEnabled(true);
    rangeStopEnabledRef.current = true;
    setSeekDraftMs(inPointMs);
  }, [asset.asset_id, asset.segment_id, inPointMs]);

  useEffect(() => {
    rangeStopEnabledRef.current = rangeStopEnabled;
  }, [rangeStopEnabled]);

  useEffect(() => {
    if (!runtime.isDesktop()) return;
    let cancelled = false;
    let resizeObserver: ResizeObserver | null = null;
    let pollTimer: number | null = null;

    async function syncBounds() {
      const host = hostRef.current;
      if (!host) return;
      const rect = host.getBoundingClientRect();
      const status = await runtime.nativePlayerSetBounds({
        x: rect.left,
        y: rect.top,
        width: rect.width,
        height: rect.height,
        scaleFactor: window.devicePixelRatio || 1,
      });
      if (!cancelled && status) setNativeStatus(status);
    }

    async function openNativePlayer() {
      setNativeError("");
      try {
        const opened = await runtime.nativePlayerOpen(asset.asset_id, inPointMs);
        if (!cancelled && opened) setNativeStatus(opened);
        await syncBounds();
        const lutStatus = await runtime.nativePlayerSetLut(true);
        if (!cancelled && lutStatus) {
          setNativeStatus(lutStatus);
          setLutPreview(Boolean(lutStatus.lut_enabled));
          setNativeError(lutStatus.error || "");
        }
        const host = hostRef.current;
        if (host) {
          resizeObserver = new ResizeObserver(() => {
            void syncBounds();
          });
          resizeObserver.observe(host);
        }
        window.addEventListener("resize", syncBounds);
        pollTimer = window.setInterval(async () => {
          try {
            const status = await runtime.nativePlayerStatus();
            if (!cancelled && status) {
              setNativeStatus(status);
              if (
                rangeStopEnabledRef.current &&
                hasPlaybackRange &&
                status.playing &&
                status.time_pos_ms !== null &&
                status.time_pos_ms !== undefined &&
                outPointMs !== null &&
                status.time_pos_ms >= outPointMs
              ) {
                rangeStopEnabledRef.current = false;
                setRangeStopEnabled(false);
                void runtime.nativePlayerPause();
              }
            }
          } catch (err) {
            if (!cancelled) {
              setNativeError(err instanceof Error ? err.message : typeof err === "string" ? err : "native player status failed");
            }
          }
        }, 500);
      } catch (err) {
        if (!cancelled) {
          setNativeError(err instanceof Error ? err.message : typeof err === "string" ? err : "native player failed");
        }
      }
    }

    void openNativePlayer();
    return () => {
      cancelled = true;
      resizeObserver?.disconnect();
      window.removeEventListener("resize", syncBounds);
      if (pollTimer !== null) window.clearInterval(pollTimer);
      stopReversePlayback();
      void runtime.nativePlayerClose();
    };
  }, [asset.asset_id, inPointMs, outPointMs, hasPlaybackRange, playerReloadToken, stopReversePlayback]);

  const setNativeStatusFromAction = useCallback(async (action: Promise<NativePlayerStatus | null>) => {
    if (!runtime.isDesktop()) return;
    try {
      const status = await action;
      if (status) setNativeStatus(status);
    } catch (err) {
      setNativeError(err instanceof Error ? err.message : typeof err === "string" ? err : "native player command failed");
    }
  }, []);

  async function togglePlayback() {
    if (!runtime.isDesktop()) return;
    stopReversePlayback();
    if (nativeStatus?.playing) {
      setRangeStopEnabled(false);
      rangeStopEnabledRef.current = false;
      await setNativeStatusFromAction(runtime.nativePlayerPause());
      return;
    }
    if (hasPlaybackRange && (currentMs < inPointMs || currentMs >= (outPointMs || 0))) {
      setRangeStopEnabled(true);
      rangeStopEnabledRef.current = true;
      await setNativeStatusFromAction(runtime.nativePlayerSeek(inPointMs));
    } else {
      const nextRangeStop = hasPlaybackRange && currentMs >= inPointMs && currentMs < (outPointMs || Number.MAX_SAFE_INTEGER);
      setRangeStopEnabled(nextRangeStop);
      rangeStopEnabledRef.current = nextRangeStop;
    }
    await setNativeStatusFromAction(runtime.nativePlayerPlay());
  }

  async function pausePlayback() {
    if (!runtime.isDesktop()) return;
    stopReversePlayback();
    setRangeStopEnabled(false);
    rangeStopEnabledRef.current = false;
    await setNativeStatusFromAction(runtime.nativePlayerPause());
  }

  async function startReversePlayback() {
    if (!runtime.isDesktop()) return;
    stopReversePlayback();
    setRangeStopEnabled(false);
    rangeStopEnabledRef.current = false;
    await setNativeStatusFromAction(runtime.nativePlayerPause());
    setReversePlaying(true);
    reverseTimerRef.current = window.setInterval(async () => {
      try {
        const status = await runtime.nativePlayerStatus();
        const now = status?.time_pos_ms ?? inPointMs;
        const floor = hasPlaybackRange ? inPointMs : 0;
        const target = Math.max(floor, now - 350);
        const nextStatus = await runtime.nativePlayerSeek(target);
        if (nextStatus) setNativeStatus(nextStatus);
        if (target <= floor) stopReversePlayback();
      } catch (err) {
        stopReversePlayback();
        setNativeError(err instanceof Error ? err.message : "reverse playback failed");
      }
    }, 220);
  }

  async function seekTo(ms: number) {
    if (!runtime.isDesktop()) return;
    const maxMs = durationMs || Math.max(ms, outPointMs || 0, inPointMs);
    const target = Math.max(0, Math.min(ms, maxMs));
    const nextRangeStop = hasPlaybackRange && target >= inPointMs && target < (outPointMs || Number.MAX_SAFE_INTEGER);
    setRangeStopEnabled(nextRangeStop);
    rangeStopEnabledRef.current = nextRangeStop;
    setSeekDraftMs(target);
    await setNativeStatusFromAction(runtime.nativePlayerSeek(target));
  }

  async function jumpBy(deltaMs: number) {
    await seekTo((nativeStatus?.time_pos_ms ?? inPointMs) + deltaMs);
  }

  async function setVolume(value: number) {
    if (!runtime.isDesktop()) return;
    await setNativeStatusFromAction(runtime.nativePlayerSetVolume(value));
  }

  async function toggleMuted() {
    if (!runtime.isDesktop()) return;
    await setNativeStatusFromAction(runtime.nativePlayerSetMuted(!nativeStatus?.muted));
  }

  async function toggleNativeLut(enabled: boolean) {
    setLutPreview(enabled);
    if (!runtime.isDesktop()) return;
    try {
      const status = await runtime.nativePlayerSetLut(enabled);
      if (status) {
        setNativeStatus(status);
        setLutPreview(Boolean(status.lut_enabled));
        setNativeError(status.error || "");
      }
    } catch (err) {
      setLutPreview(false);
      setNativeError(err instanceof Error ? err.message : "LUT preview failed");
    }
  }

  return {
    hostRef,
    unsupported,
    setUnsupported,
    lutPreview,
    setLutPreview,
    nativeStatus,
    nativeError,
    setNativeError,
    isSeeking,
    setIsSeeking,
    setSeekDraftMs,
    reversePlaying,
    videoSrc,
    timeline: {
      inPointMs,
      outPointMs,
      hasPlaybackRange,
      durationMs,
      timelineEndMs,
      currentMs,
      inPointPercent,
      outPointPercent,
      currentPercent,
    } satisfies VideoLoupeTimeline,
    setNativeStatusFromAction,
    reloadPlayer: () => setPlayerReloadToken((value) => value + 1),
    togglePlayback,
    pausePlayback,
    startReversePlayback,
    seekTo,
    jumpBy,
    setVolume,
    toggleMuted,
    toggleNativeLut,
  };
}
