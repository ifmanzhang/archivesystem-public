import { act, cleanup, fireEvent, render, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { makeCanonicalJob } from "../../../__tests__/componentTestFactories";
import { VideoProxyCacheWarning } from "../components/VideoProxyCacheWarning";
import {
  VIDEO_PROXY_CACHE_ACTIVE_CHECK_MS,
  VIDEO_PROXY_CACHE_RESET_BYTES,
  VIDEO_PROXY_CACHE_WARNING_BYTES,
  useVideoProxyCacheWarning,
} from "../hooks/useVideoProxyCacheWarning";
import { makeStorageHealth, makeStorageSummary } from "./testFactories";

const apiMocks = vi.hoisted(() => ({
  storageSummary: vi.fn(),
  storageHealth: vi.fn(),
}));

vi.mock("../api/storage", () => ({
  storageApi: {
    storageSummary: apiMocks.storageSummary,
    storageHealth: apiMocks.storageHealth,
  },
}));

describe("video proxy cache warning", () => {
  const storage = new Map<string, string>();

  beforeEach(() => {
    apiMocks.storageSummary.mockReset();
    apiMocks.storageHealth.mockReset();
    storage.clear();
    Object.defineProperty(window, "localStorage", {
      configurable: true,
      value: {
        getItem: vi.fn((key: string) => storage.get(key) ?? null),
        setItem: vi.fn((key: string, value: string) => storage.set(key, value)),
        removeItem: vi.fn((key: string) => storage.delete(key)),
      },
    });
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("shows only after the 10 GiB threshold and opens storage from the banner", async () => {
    const openStorage = vi.fn();
    apiMocks.storageSummary.mockResolvedValue(makeStorageSummary({ artifacts: { ...makeStorageSummary().artifacts, video_proxies: { files: 3, bytes: VIDEO_PROXY_CACHE_WARNING_BYTES + 1, assets: 3 } } }));
    apiMocks.storageHealth.mockResolvedValue(makeStorageHealth());

    const { result } = renderHook(() => useVideoProxyCacheWarning({ unlocked: true, jobs: [], onOpenStorage: openStorage }));
    await waitFor(() => expect(result.current.warning?.totalBytes).toBeGreaterThan(VIDEO_PROXY_CACHE_WARNING_BYTES));

    const view = render(
      <VideoProxyCacheWarning
        warning={result.current.warning}
        onOpenStorage={result.current.openStorage}
        onSnoozeToday={result.current.snoozeToday}
        onDismiss={result.current.dismiss}
      />,
    );
    fireEvent.click(view.getByText("去数据管理"));
    expect(openStorage).toHaveBeenCalledTimes(1);
  });

  it("does not warn below threshold and resets after dropping under 8 GiB", async () => {
    apiMocks.storageSummary
      .mockResolvedValueOnce(makeStorageSummary({ artifacts: { ...makeStorageSummary().artifacts, video_proxies: { files: 3, bytes: VIDEO_PROXY_CACHE_WARNING_BYTES + 1, assets: 3 } } }))
      .mockResolvedValueOnce(makeStorageSummary({ artifacts: { ...makeStorageSummary().artifacts, video_proxies: { files: 1, bytes: VIDEO_PROXY_CACHE_RESET_BYTES - 1, assets: 1 } } }));
    apiMocks.storageHealth.mockResolvedValue(makeStorageHealth());

    const { result } = renderHook(() => useVideoProxyCacheWarning({ unlocked: true, jobs: [], onOpenStorage: vi.fn() }));
    await waitFor(() => expect(result.current.warning).not.toBeNull());
    await act(async () => {
      result.current.snoozeToday();
      await result.current.checkNow("cleanup");
    });

    expect(result.current.warning).toBeNull();
    expect(window.localStorage.getItem("archivesystem.videoProxyCacheWarning.snoozeDate")).toBeNull();
  });

  it("snoozes repeated warnings for the current day", async () => {
    apiMocks.storageSummary.mockResolvedValue(
      makeStorageSummary({ artifacts: { ...makeStorageSummary().artifacts, video_proxies: { files: 5, bytes: VIDEO_PROXY_CACHE_WARNING_BYTES + 1000, assets: 5 } } }),
    );
    apiMocks.storageHealth.mockResolvedValue(makeStorageHealth());

    const { result } = renderHook(() => useVideoProxyCacheWarning({ unlocked: true, jobs: [], onOpenStorage: vi.fn() }));
    await waitFor(() => expect(result.current.warning).not.toBeNull());

    act(() => result.current.snoozeToday());
    await act(async () => {
      await result.current.checkNow("manual");
    });

    expect(result.current.warning).toBeNull();
  });

  it("rechecks when a video proxy job reaches a terminal status", async () => {
    apiMocks.storageSummary.mockResolvedValue(
      makeStorageSummary({ artifacts: { ...makeStorageSummary().artifacts, video_proxies: { files: 2, bytes: VIDEO_PROXY_CACHE_WARNING_BYTES + 1, assets: 2 } } }),
    );
    apiMocks.storageHealth.mockResolvedValue(makeStorageHealth());
    const running = makeCanonicalJob({ job_id: "video-proxy-1", job_kind: "video", status: "running", phase: "video_proxy" });
    const completed = makeCanonicalJob({ job_id: "video-proxy-1", job_kind: "video", status: "completed", phase: "video_proxy", processed_items: 10 });

    const { rerender } = renderHook(({ jobs }) => useVideoProxyCacheWarning({ unlocked: true, jobs, onOpenStorage: vi.fn() }), {
      initialProps: { jobs: [running] },
    });
    await waitFor(() => expect(apiMocks.storageSummary).toHaveBeenCalledTimes(1));

    rerender({ jobs: [completed] });
    await waitFor(() => expect(apiMocks.storageSummary).toHaveBeenCalledTimes(2));
  });

  it("throttles active video proxy checks to one minute", async () => {
    vi.useFakeTimers();
    apiMocks.storageSummary.mockResolvedValue(makeStorageSummary());
    apiMocks.storageHealth.mockResolvedValue(makeStorageHealth());
    const running = makeCanonicalJob({ job_id: "video-proxy-1", job_kind: "video", status: "running", phase: "video_proxy" });

    renderHook(() => useVideoProxyCacheWarning({ unlocked: true, jobs: [running], onOpenStorage: vi.fn() }));
    await act(async () => {
      await Promise.resolve();
    });
    expect(apiMocks.storageHealth).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(VIDEO_PROXY_CACHE_ACTIVE_CHECK_MS - 1);
    });
    expect(apiMocks.storageHealth).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(apiMocks.storageHealth).toHaveBeenCalledTimes(2);
  });
});
