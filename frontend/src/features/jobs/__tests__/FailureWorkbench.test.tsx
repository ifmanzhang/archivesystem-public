import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FailureWorkbench } from "../components/FailureWorkbench";
import type { CanonicalJob, CanonicalJobItem, JobFailureSummary } from "../models";

const apiMocks = vi.hoisted(() => ({
  listJobs: vi.fn(),
  failureSummary: vi.fn(),
  listJobItems: vi.fn(),
  retryJob: vi.fn(),
  ignoreJobItems: vi.fn(),
  resolveJobItems: vi.fn(),
}));

vi.mock("../api", () => ({
  jobsApi: apiMocks,
}));

describe("FailureWorkbench", () => {
  beforeEach(() => {
    apiMocks.listJobs.mockReset();
    apiMocks.failureSummary.mockReset();
    apiMocks.listJobItems.mockReset();
    apiMocks.retryJob.mockReset();
    apiMocks.ignoreJobItems.mockReset();
    apiMocks.resolveJobItems.mockReset();
  });

  afterEach(() => {
    cleanup();
  });

  it("loads canonical failures and retries selected retryable items", async () => {
    apiMocks.listJobs.mockResolvedValue([makeJob()]);
    apiMocks.failureSummary.mockResolvedValue(makeSummary());
    apiMocks.listJobItems.mockResolvedValue([makeItem()]);
    apiMocks.retryJob.mockResolvedValue(makeJob({ job_id: "retry-job", retry_of_job_id: "job-1", failed_items: 0, status: "queued" }));

    render(<FailureWorkbench selectedRootId="root-1" onError={vi.fn()} />);

    await waitFor(() => expect(screen.getAllByText("decode").length).toBeGreaterThan(0));
    await waitForIdle();
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "重试选中" }));

    await waitFor(() =>
      expect(apiMocks.retryJob).toHaveBeenCalledWith("job-1", {
        mode: "retry_selected",
        item_ids: ["item-1"],
      }),
    );
  });

  it("marks selected items resolved or ignored through runtime item actions", async () => {
    apiMocks.listJobs.mockResolvedValue([makeJob()]);
    apiMocks.failureSummary.mockResolvedValue(makeSummary());
    apiMocks.listJobItems.mockResolvedValue([makeItem()]);
    apiMocks.resolveJobItems.mockResolvedValue({ updated_items: 1 });
    apiMocks.ignoreJobItems.mockResolvedValue({ updated_items: 1 });

    render(<FailureWorkbench selectedRootId="" onError={vi.fn()} />);

    await waitFor(() => expect(screen.getByText("source missing")).toBeTruthy());
    await waitForIdle();
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "标记解决" }));

    await waitFor(() => expect(apiMocks.resolveJobItems).toHaveBeenCalledWith("job-1", ["item-1"]));
    await waitForIdle();

    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "忽略" }));

    await waitFor(() => expect(apiMocks.ignoreJobItems).toHaveBeenCalledWith("job-1", ["item-1"]));
  });

  it("filters jobs by root and retries only selected actionable retryable failures", async () => {
    const jobs = [
      makeJob({ job_id: "other-root-job", root_id: "root-2", failed_items: 2 }),
      makeJob({ job_id: "job-1", root_id: "root-1", failed_items: 4 }),
    ];
    apiMocks.listJobs.mockImplementation(({ root_id }: { root_id?: string }) => Promise.resolve(jobs.filter((job) => !root_id || job.root_id === root_id)));
    apiMocks.failureSummary.mockResolvedValue(
      makeSummary({
        total_failed_items: 3,
        retryable_items: 2,
        blocked_items: 1,
        ignored_items: 1,
        buckets: [
          { bucket: "decode", status: "failed", retryable: true, requires_user_action: false, severity: "warning", count: 1 },
          { bucket: "cancelled", status: "cancelled", retryable: true, requires_user_action: false, severity: "warning", count: 1 },
          { bucket: "conflict", status: "failed", retryable: false, requires_user_action: true, severity: "error", count: 1 },
          { bucket: "ignored", status: "ignored", retryable: true, requires_user_action: false, severity: "info", count: 1 },
        ],
      }),
    );
    apiMocks.listJobItems.mockResolvedValue([
      makeItem({ item_id: "retry-failed", status: "failed", retryable: 1, relative_path: "Day1/retry.raw" }),
      makeItem({ item_id: "retry-cancelled", status: "cancelled", retryable: 1, relative_path: "Day1/cancelled.raw" }),
      makeItem({ item_id: "blocked", status: "failed", retryable: 0, requires_user_action: 1, relative_path: "Day1/conflict.raw" }),
      makeItem({ item_id: "ignored", status: "ignored", retryable: 1, relative_path: "Day1/ignored.raw" }),
    ]);
    apiMocks.retryJob.mockResolvedValue(makeJob({ job_id: "retry-job", retry_of_job_id: "job-1", failed_items: 0, status: "queued" }));

    render(<FailureWorkbench selectedRootId="root-1" onError={vi.fn()} />);

    await waitFor(() => expect(apiMocks.failureSummary).toHaveBeenCalledWith("job-1"));
    await waitForIdle();
    expect(apiMocks.listJobs).toHaveBeenCalledWith(expect.objectContaining({ limit: 500, root_id: "root-1" }));
    expect(screen.queryByText("other-root-job")).toBeNull();
    for (const checkbox of screen.getAllByRole("checkbox")) {
      fireEvent.click(checkbox);
    }
    fireEvent.click(screen.getByRole("button", { name: "重试选中" }));

    await waitFor(() =>
      expect(apiMocks.retryJob).toHaveBeenCalledWith("job-1", {
        mode: "retry_selected",
        item_ids: ["retry-failed", "retry-cancelled"],
      }),
    );
  });

  it("clears selected item ids when switching between failed jobs", async () => {
    apiMocks.listJobs.mockResolvedValue([
      makeJob({ job_id: "job-1", failed_items: 1 }),
      makeJob({ job_id: "job-2", failed_items: 1 }),
    ]);
    apiMocks.failureSummary.mockResolvedValue(makeSummary());
    apiMocks.listJobItems.mockImplementation((jobId: string) =>
      Promise.resolve([
        makeItem({
          job_id: jobId,
          item_id: jobId === "job-1" ? "item-job-1" : "item-job-2",
          relative_path: jobId === "job-1" ? "Day1/a.raw" : "Day2/b.raw",
        }),
      ]),
    );
    apiMocks.retryJob.mockResolvedValue(makeJob({ job_id: "retry-job", retry_of_job_id: "job-2", failed_items: 0, status: "queued" }));

    render(<FailureWorkbench selectedRootId="root-1" onError={vi.fn()} />);

    await waitFor(() => expect(screen.getByText("Day1/a.raw")).toBeTruthy());
    await waitForIdle();
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(document.querySelectorAll(".failure-job-row")[1] as HTMLElement);

    await waitFor(() => expect(screen.getByText("Day2/b.raw")).toBeTruthy());
    await waitForIdle();
    const retrySelected = screen.getByRole("button", { name: "重试选中" }) as HTMLButtonElement;
    expect(retrySelected.disabled).toBe(true);
    fireEvent.click(retrySelected);

    expect(apiMocks.retryJob).not.toHaveBeenCalled();
  });

  it("disables item selection until the refresh after resolving finishes", async () => {
    apiMocks.listJobs.mockResolvedValue([makeJob()]);
    apiMocks.failureSummary.mockResolvedValue(makeSummary());
    apiMocks.listJobItems.mockResolvedValue([makeItem()]);
    let finishResolve: (value: { updated_items: number }) => void = () => undefined;
    apiMocks.resolveJobItems.mockReturnValue(new Promise((resolve) => (finishResolve = resolve)));

    render(<FailureWorkbench selectedRootId="" onError={vi.fn()} />);

    await waitFor(() => expect(screen.getByText("source missing")).toBeTruthy());
    await waitForIdle();
    const checkbox = () => screen.getByRole("checkbox") as HTMLInputElement;
    expect(checkbox().disabled).toBe(false);
    fireEvent.click(checkbox());
    fireEvent.click(screen.getByRole("button", { name: "标记解决" }));

    expect(checkbox().disabled).toBe(true);
    finishResolve({ updated_items: 1 });
    await waitForIdle();
    expect(checkbox().disabled).toBe(false);
  });
});

// 操作后组件会重新加载并清空勾选；忙碌状态结束后再继续，避免勾选被随后的刷新清掉。
async function waitForIdle() {
  await waitFor(() => expect((screen.getByRole("button", { name: "刷新" }) as HTMLButtonElement).disabled).toBe(false));
}

function makeJob(overrides: Partial<CanonicalJob> = {}): CanonicalJob {
  return {
    job_id: "job-1",
    job_kind: "thumbnail",
    status: "completed_with_errors",
    phase: "completed",
    root_id: "root-1",
    asset_id: null,
    folder_path: "Day1",
    scope_json: null,
    options_json: null,
    total_items: 1,
    processed_items: 1,
    success_items: 0,
    failed_items: 1,
    skipped_items: 0,
    progress_json: null,
    retry_of_job_id: null,
    attempt_index: 1,
    retry_policy_json: null,
    error_code: null,
    error_message: null,
    failure_category: null,
    severity: null,
    retryable: 0,
    requires_user_action: 0,
    report_path: null,
    result_path: null,
    created_at: "2026-01-01 00:00:00",
    queued_at: "2026-01-01 00:00:00",
    started_at: "2026-01-01 00:00:01",
    paused_at: null,
    finished_at: "2026-01-01 00:00:02",
    last_heartbeat_at: "2026-01-01 00:00:02",
    ...overrides,
  };
}

function makeItem(overrides: Partial<CanonicalJobItem> = {}): CanonicalJobItem {
  return {
    item_id: "item-1",
    job_id: "job-1",
    stage: "thumbnailing",
    status: "failed",
    asset_id: "asset-1",
    relative_path: "Day1/image.raw",
    source_json: null,
    attempt_index: 1,
    total_units: 0,
    processed_units: 0,
    bytes_total: 0,
    bytes_processed: 0,
    error_code: "decode",
    error_message: "source missing",
    failure_category: "decode",
    severity: "warning",
    retryable: 1,
    requires_user_action: 0,
    diagnostic_json: null,
    created_at: "2026-01-01 00:00:00",
    started_at: "2026-01-01 00:00:01",
    finished_at: "2026-01-01 00:00:02",
    ...overrides,
  };
}

function makeSummary(overrides: Partial<JobFailureSummary> = {}): JobFailureSummary {
  return {
    job_id: "job-1",
    total_failed_items: 1,
    retryable_items: 1,
    blocked_items: 0,
    requires_user_action_items: 0,
    ignored_items: 0,
    resolved_items: 0,
    buckets: [
      {
        bucket: "decode",
        status: "failed",
        retryable: true,
        requires_user_action: false,
        severity: "warning",
        count: 1,
      },
    ],
    ...overrides,
  };
}
