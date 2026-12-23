import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useJobs } from "../hooks/useJobs";
import type { CanonicalJob } from "../models";
import { makeCanonicalJob } from "../../../__tests__/componentTestFactories";

const apiMocks = vi.hoisted(() => ({
  jobs: vi.fn(),
  pauseJob: vi.fn(),
  resumeJob: vi.fn(),
  cancelJob: vi.fn(),
  jobEventsUrl: vi.fn(() => "mock://jobs"),
}));

vi.mock("../api", () => ({
  jobsApi: {
    listJobs: apiMocks.jobs,
    pauseJob: apiMocks.pauseJob,
    resumeJob: apiMocks.resumeJob,
    cancelJob: apiMocks.cancelJob,
    jobEventsUrl: apiMocks.jobEventsUrl,
  },
}));

class MockEventSource {
  static instances: MockEventSource[] = [];

  readonly url: string;
  onerror: (() => void) | null = null;
  close = vi.fn();
  private readonly listeners = new Map<string, Array<(event: MessageEvent) => void>>();

  constructor(url: string) {
    this.url = url;
    MockEventSource.instances.push(this);
  }

  addEventListener(type: string, listener: EventListenerOrEventListenerObject) {
    const callbacks = this.listeners.get(type) ?? [];
    callbacks.push((event: MessageEvent) => {
      if (typeof listener === "function") {
        listener(event);
      } else {
        listener.handleEvent(event);
      }
    });
    this.listeners.set(type, callbacks);
  }

  emitJobs(jobs: CanonicalJob[]) {
    const event = { data: JSON.stringify(jobs) } as MessageEvent;
    for (const listener of this.listeners.get("jobs") ?? []) listener(event);
  }
}

describe("useJobs", () => {
  const originalEventSource = window.EventSource;

  beforeEach(() => {
    apiMocks.jobs.mockReset();
    apiMocks.pauseJob.mockReset();
    apiMocks.resumeJob.mockReset();
    apiMocks.cancelJob.mockReset();
    apiMocks.jobEventsUrl.mockClear();
    MockEventSource.instances = [];
    window.EventSource = MockEventSource as unknown as typeof EventSource;
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    if (originalEventSource) {
      window.EventSource = originalEventSource;
    } else {
      delete (window as Window & { EventSource?: typeof EventSource }).EventSource;
    }
  });

  it("refreshes jobs, scopes active jobs, and applies SSE completion events", async () => {
    const refreshOnComplete = vi.fn().mockResolvedValue(undefined);
    const onError = vi.fn();
    const running = makeCanonicalJob({ job_id: "job-1", root_id: "root-1", status: "running" });
    const otherRoot = makeCanonicalJob({ job_id: "job-2", root_id: "root-2", status: "running" });
    const completed = makeCanonicalJob({ job_id: "job-1", root_id: "root-1", status: "completed", processed_items: 10 });
    apiMocks.jobs.mockResolvedValue([running, otherRoot]);

    const { result } = renderHook(() =>
      useJobs({
        unlocked: true,
        selectedRootId: "root-1",
        onCompletionRefresh: refreshOnComplete,
        onError,
      }),
    );

    await waitFor(() => expect(result.current.jobs).toHaveLength(2));
    expect(result.current.scopedActiveJobs.map((job) => job.job_id)).toEqual(["job-1"]);
    expect(MockEventSource.instances[0]?.url).toBe("mock://jobs");

    act(() => {
      MockEventSource.instances[0].emitJobs([completed]);
    });

    await waitFor(() => expect(refreshOnComplete).toHaveBeenCalledTimes(1));
    expect(result.current.hasProgressJobs).toBe(false);
    expect(onError).not.toHaveBeenCalled();
  });

  it("does not let an older HTTP snapshot overwrite a newer SSE snapshot", async () => {
    let resolveInitial: ((jobs: CanonicalJob[]) => void) | undefined;
    apiMocks.jobs.mockReturnValueOnce(
      new Promise<CanonicalJob[]>((resolve) => {
        resolveInitial = resolve;
      }),
    );
    const completed = makeCanonicalJob({ job_id: "race-job", status: "completed", processed_items: 10 });
    const staleRunning = makeCanonicalJob({ job_id: "race-job", status: "running", processed_items: 2 });
    const { result } = renderHook(() =>
      useJobs({
        unlocked: true,
        selectedRootId: "",
        onCompletionRefresh: vi.fn().mockResolvedValue(undefined),
        onError: vi.fn(),
      }),
    );
    await waitFor(() => expect(MockEventSource.instances).toHaveLength(1));

    act(() => MockEventSource.instances[0].emitJobs([completed]));
    await waitFor(() => expect(result.current.jobs[0]?.status).toBe("completed"));
    await act(async () => resolveInitial?.([staleRunning]));

    expect(result.current.jobs[0]?.status).toBe("completed");
  });

  it("does not let an older SSE snapshot revive a terminal HTTP snapshot", async () => {
    const completed = makeCanonicalJob({ job_id: "race-job", status: "completed", processed_items: 10 });
    const staleRunning = makeCanonicalJob({ job_id: "race-job", status: "running", processed_items: 2 });
    apiMocks.jobs.mockResolvedValue([completed]);
    const { result } = renderHook(() =>
      useJobs({
        unlocked: true,
        selectedRootId: "",
        onCompletionRefresh: vi.fn().mockResolvedValue(undefined),
        onError: vi.fn(),
      }),
    );

    await waitFor(() => expect(result.current.jobs[0]?.status).toBe("completed"));
    act(() => MockEventSource.instances[0].emitJobs([staleRunning]));

    await waitFor(() => expect(result.current.jobs[0]?.status).toBe("completed"));
    expect(result.current.jobs[0]?.processed_items).toBe(10);
  });

  it("routes pause, resume, and cancel through the jobs domain API", async () => {
    const running = makeCanonicalJob({ job_id: "job-1", status: "running" });
    const paused = makeCanonicalJob({ job_id: "job-1", status: "paused" });
    apiMocks.jobs.mockResolvedValueOnce([running]).mockResolvedValue([paused]);
    apiMocks.pauseJob.mockResolvedValue(undefined);
    apiMocks.resumeJob.mockResolvedValue(undefined);
    apiMocks.cancelJob.mockResolvedValue(undefined);

    const { result } = renderHook(() =>
      useJobs({
        unlocked: true,
        selectedRootId: "",
        onCompletionRefresh: vi.fn().mockResolvedValue(undefined),
        onError: vi.fn(),
      }),
    );

    await waitFor(() => expect(result.current.jobs[0]?.status).toBe("running"));
    await act(async () => {
      await result.current.pauseJob("job-1");
      await result.current.resumeJob("job-1");
      await result.current.cancelJob("job-1");
    });

    expect(apiMocks.pauseJob).toHaveBeenCalledWith("job-1");
    expect(apiMocks.resumeJob).toHaveBeenCalledWith("job-1");
    expect(apiMocks.cancelJob).toHaveBeenCalledWith("job-1");
  });

  it("refreshes on invalidation without reconnecting the SSE stream", async () => {
    apiMocks.jobs.mockResolvedValue([makeCanonicalJob({ status: "running" })]);
    const { result } = renderHook(() =>
      useJobs({
        unlocked: true,
        selectedRootId: "",
        onCompletionRefresh: vi.fn().mockResolvedValue(undefined),
        onError: vi.fn(),
      }),
    );
    await waitFor(() => expect(result.current.jobs).toHaveLength(1));

    act(() => result.current.triggerJobRefresh());

    await waitFor(() => expect(apiMocks.jobs).toHaveBeenCalledTimes(2));
    expect(MockEventSource.instances).toHaveLength(1);
  });

  it("reconciles stale progress jobs when SSE misses the terminal event", async () => {
    vi.useFakeTimers();
    const refreshOnComplete = vi.fn().mockResolvedValue(undefined);
    const onError = vi.fn();
    const queued = makeCanonicalJob({ job_id: "queued-thumb", root_id: "root-1", job_kind: "thumbnail", status: "queued", phase: "queued" });
    apiMocks.jobs.mockResolvedValueOnce([queued]).mockResolvedValue([]);

    const { result } = renderHook(() =>
      useJobs({
        unlocked: true,
        selectedRootId: "root-1",
        onCompletionRefresh: refreshOnComplete,
        onError,
      }),
    );

    await act(async () => {
      await Promise.resolve();
    });
    expect(result.current.hasProgressJobs).toBe(true);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });

    expect(result.current.hasProgressJobs).toBe(false);
    expect(apiMocks.jobs).toHaveBeenCalledTimes(2);
    expect(refreshOnComplete).toHaveBeenCalledTimes(1);
    expect(onError).not.toHaveBeenCalled();
  });
});
