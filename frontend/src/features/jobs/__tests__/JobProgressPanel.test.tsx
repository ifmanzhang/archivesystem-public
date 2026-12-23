import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { makeCanonicalJob } from "../../../__tests__/componentTestFactories";
import { JobProgressPanel } from "../components/JobProgressPanel";

describe("JobProgressPanel controls", () => {
  afterEach(() => cleanup());

  it("does not offer controls for plan jobs that have no safe-boundary worker", () => {
    render(
      <JobProgressPanel
        jobs={[makeCanonicalJob({ job_kind: "storage_cleanup", phase: "executing" })]}
        onCancel={vi.fn()}
        onPause={vi.fn()}
        onResume={vi.fn()}
      />,
    );

    expect(screen.queryByTitle("暂停任务")).toBeNull();
    expect(screen.queryByTitle("取消任务")).toBeNull();
  });

  it("keeps pause and cancel available for safe-boundary processing jobs", () => {
    render(
      <JobProgressPanel
        jobs={[makeCanonicalJob({ job_kind: "scan", status: "running" })]}
        onCancel={vi.fn()}
        onPause={vi.fn()}
        onResume={vi.fn()}
      />,
    );

    expect(screen.getByTitle("暂停任务")).toBeTruthy();
    expect(screen.getByTitle("取消任务")).toBeTruthy();
  });
});
