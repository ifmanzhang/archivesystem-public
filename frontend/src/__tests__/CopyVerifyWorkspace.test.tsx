import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CopyVerifyWorkspace } from "../components/CopyVerifyWorkspace";
import { makeCopyJob } from "./componentTestFactories";

function renderCopyWorkspace(job = makeCopyJob()) {
  return render(
    <CopyVerifyWorkspace
      algorithm="xxhash64"
      setAlgorithm={vi.fn()}
      sourcePath="C:\\source"
      sourcePaths={["C:\\source"]}
      destinationPath="D:\\dest"
      destinationPaths={["D:\\dest"]}
      copyJobs={[job]}
      selectedJobId={job.job_id}
      selectedJob={job}
      busy={false}
      onCreateJob={vi.fn()}
      onRefresh={vi.fn()}
      onSelectJob={vi.fn()}
      onClearSelection={vi.fn()}
      onControlJob={vi.fn()}
    />,
  );
}

describe("CopyVerifyWorkspace progress colors", () => {
  it("keeps copy and verify progress bars distinct when the job has no errors", () => {
    const view = renderCopyWorkspace(makeCopyJob({ conflict_files: 0, failed_files: 0, critical_failures: 0 }));

    expect(view.container.querySelector(".copy-progress-card")?.className).not.toContain("has-copy-errors");
    expect(view.container.querySelector(".copy-progress-copy")).not.toBeNull();
    expect(view.container.querySelector(".copy-progress-verify")).not.toBeNull();
  });

  it("marks progress bars as error state when conflict, failed, or critical counts appear", () => {
    const view = renderCopyWorkspace(makeCopyJob({ conflict_files: 1, failed_files: 0, critical_failures: 0 }));

    expect(view.container.querySelector(".copy-progress-card")?.className).toContain("has-copy-errors");
  });

  it("does not offer resume for terminal copy jobs", () => {
    const view = renderCopyWorkspace(makeCopyJob({ status: "completed_with_errors" }));
    const resumeButton = Array.from(view.container.querySelectorAll(".copy-actions button")).find((button) => button.textContent?.includes("继续"));

    expect((resumeButton as HTMLButtonElement).disabled).toBe(true);
  });
});
