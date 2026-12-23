import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LeftSidebar } from "../components/LeftSidebar";
import { makeCanonicalJob } from "./componentTestFactories";

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("LeftSidebar shell component regressions", () => {
  it("keeps shell, collapse/resize chrome, and job controls isolated from module children", async () => {
    const user = userEvent.setup();
    const setLeftRailCollapsed = vi.fn();
    const startRailResize = vi.fn();
    const pauseJob = vi.fn();
    const resumeJob = vi.fn();
    const cancelJob = vi.fn();
    const { container } = render(
      <LeftSidebar
        leftRailCollapsed={false}
        setLeftRailCollapsed={setLeftRailCollapsed}
        startRailResize={startRailResize}
        activeJobs={[makeCanonicalJob({ job_id: "job-1", status: "running", processed_items: 4 })]}
        pauseJob={pauseJob}
        resumeJob={resumeJob}
        cancelJob={cancelJob}
      >
        <div data-testid="library-sidebar-container">Library module</div>
      </LeftSidebar>,
    );

    expect(screen.getByTestId("library-sidebar-container").textContent).toBe("Library module");
    await user.click(container.querySelector(".rail-collapse-left") as HTMLButtonElement);
    fireEvent.mouseDown(container.querySelector(".rail-resize-left") as HTMLButtonElement);
    const jobButtons = container.querySelectorAll(".job-cancel-button");
    await user.click(jobButtons[0] as HTMLButtonElement);
    await user.click(jobButtons[1] as HTMLButtonElement);

    expect(setLeftRailCollapsed).toHaveBeenCalledWith(true);
    expect(startRailResize).toHaveBeenCalledWith("left", expect.anything());
    expect(pauseJob).toHaveBeenCalledWith("job-1");
    expect(cancelJob).toHaveBeenCalledWith("job-1");
    expect(resumeJob).not.toHaveBeenCalled();
  });

  it("groups queued and running thumbnail jobs for the same root into one progress card", async () => {
    const user = userEvent.setup();
    const cancelJob = vi.fn();
    const { container } = render(
      <LeftSidebar
        leftRailCollapsed={false}
        setLeftRailCollapsed={vi.fn()}
        startRailResize={vi.fn()}
        activeJobs={[
          makeCanonicalJob({
            job_id: "queued-thumb",
            job_kind: "thumbnail",
            status: "queued",
            phase: "queued",
            total_items: 0,
            processed_items: 0,
          }),
          makeCanonicalJob({
            job_id: "running-thumb",
            job_kind: "thumbnail",
            status: "running",
            phase: "thumbnailing",
            total_items: 142,
            processed_items: 81,
          }),
        ]}
        pauseJob={vi.fn()}
        resumeJob={vi.fn()}
        cancelJob={cancelJob}
      >
        <div data-testid="library-sidebar-container">Library module</div>
      </LeftSidebar>,
    );

    expect(container.querySelectorAll(".job-progress-card")).toHaveLength(1);
    expect(container.querySelector(".job-progress-count")?.textContent).toBe("81/142");
    expect((container.querySelector(".job-progress-bar span") as HTMLSpanElement).style.width).toBe("57%");

    await user.click(container.querySelectorAll(".job-cancel-button")[1] as HTMLButtonElement);

    expect(cancelJob).toHaveBeenCalledWith("queued-thumb");
    expect(cancelJob).toHaveBeenCalledWith("running-thumb");
  });

  it("locks video progress controls while cancellation is being applied", () => {
    const { container } = render(
      <LeftSidebar
        leftRailCollapsed={false}
        setLeftRailCollapsed={vi.fn()}
        startRailResize={vi.fn()}
        activeJobs={[
          makeCanonicalJob({
            job_id: "video-proxy-1",
            job_kind: "video",
            status: "cancelling",
            phase: "video_proxy",
            total_items: 1,
            processed_items: 0,
          }),
        ]}
        pauseJob={vi.fn()}
        resumeJob={vi.fn()}
        cancelJob={vi.fn()}
      >
        <div data-testid="library-sidebar-container">Library module</div>
      </LeftSidebar>,
    );

    const buttons = Array.from(container.querySelectorAll(".job-cancel-button")) as HTMLButtonElement[];
    expect(buttons).toHaveLength(2);
    expect(buttons.every((button) => button.disabled)).toBe(true);
  });

  it("shows image cluster jobs with user-facing progress labels", () => {
    render(
      <LeftSidebar
        leftRailCollapsed={false}
        setLeftRailCollapsed={vi.fn()}
        startRailResize={vi.fn()}
        activeJobs={[
          makeCanonicalJob({
            job_id: "cluster-job",
            job_kind: "image_cluster",
            status: "running",
            phase: "clustering_similarity",
            total_items: 4,
            processed_items: 2,
            progress_json: JSON.stringify({
              phase_label: "正在计算加权相似度",
              processed: 2,
              total: 4,
            }),
          }),
        ]}
        pauseJob={vi.fn()}
        resumeJob={vi.fn()}
        cancelJob={vi.fn()}
      >
        <div data-testid="library-sidebar-container">Library module</div>
      </LeftSidebar>,
    );

    expect(screen.getByText("聚类图谱")).toBeTruthy();
    expect(screen.getByText("正在计算加权相似度")).toBeTruthy();
  });
});
