import { describe, expect, it } from "vitest";
import { makeCanonicalJob } from "../../../__tests__/componentTestFactories";
import { buildJobProgressViewModels, jobKindLabel } from "../utils/jobProgressViewModel";

describe("canonical job progress view model", () => {
  it("does not add failed and skipped items to processed_items a second time", () => {
    const [viewModel] = buildJobProgressViewModels([
      makeCanonicalJob({
        job_kind: "scan",
        phase: "processing",
        total_items: 10,
        processed_items: 7,
        success_items: 4,
        failed_items: 2,
        skipped_items: 1,
      }),
    ]);

    expect(viewModel.processedItems).toBe(7);
    expect(viewModel.failedItems).toBe(2);
    expect(viewModel.percent).toBe(70);
  });

  it("groups thumbnail jobs for a root using canonical counters", () => {
    const viewModels = buildJobProgressViewModels([
      makeCanonicalJob({ job_id: "queued", job_kind: "thumbnail", status: "queued", phase: "queued", total_items: 0, processed_items: 0 }),
      makeCanonicalJob({ job_id: "running", job_kind: "thumbnail", status: "running", phase: "thumbnailing", total_items: 142, processed_items: 81 }),
    ]);

    expect(viewModels).toHaveLength(1);
    expect(viewModels[0]).toMatchObject({ totalItems: 142, processedItems: 81, percent: 57, title: "生成预览图 × 2" });
  });

  it("labels canonical copy jobs explicitly", () => {
    expect(jobKindLabel("copy_verify")).toBe("拷贝校验");
  });
});
