import { describe, expect, it } from "vitest";
import { makeCanonicalJob } from "../../../__tests__/componentTestFactories";
import { activeJobsForRoot, canCancelJob, canPauseJob, canResumeJob, isActiveJob, isTerminalJob, safeJsonObject } from "../utils/jobModel";

describe("canonical job model", () => {
  it("uses the canonical lifecycle without a queued-to-created alias", () => {
    expect(isActiveJob(makeCanonicalJob({ status: "queued" }))).toBe(true);
    expect(canPauseJob(makeCanonicalJob({ status: "queued" }))).toBe(true);
    expect(canResumeJob(makeCanonicalJob({ status: "paused" }))).toBe(true);
    expect(canResumeJob(makeCanonicalJob({ status: "completed_with_errors" }))).toBe(false);
    expect(canCancelJob(makeCanonicalJob({ status: "cancelling" }))).toBe(false);
    expect(canPauseJob(makeCanonicalJob({ job_kind: "storage_cleanup", status: "running" }))).toBe(false);
    expect(canCancelJob(makeCanonicalJob({ job_kind: "archive_package", status: "queued" }))).toBe(false);
    expect(canCancelJob(makeCanonicalJob({ job_kind: "plugin_defined", status: "running" }))).toBe(false);
    expect(isTerminalJob(makeCanonicalJob({ status: "blocked" }))).toBe(true);
  });

  it("decodes only JSON objects and safely rejects malformed extension fields", () => {
    expect(safeJsonObject('{"phase_label":"Working"}')).toEqual({ phase_label: "Working" });
    expect(safeJsonObject("[1,2]")).toEqual({});
    expect(safeJsonObject("not-json")).toEqual({});
    expect(safeJsonObject(null)).toEqual({});
  });

  it("selects active jobs for the current root", () => {
    const jobs = [
      makeCanonicalJob({ job_id: "root-a", root_id: "root-a", status: "running" }),
      makeCanonicalJob({ job_id: "root-b", root_id: "root-b", status: "paused" }),
      makeCanonicalJob({ job_id: "done", root_id: "root-a", status: "completed" }),
    ];

    expect(activeJobsForRoot(jobs, "root-a").map((job) => job.job_id)).toEqual(["root-a"]);
  });
});
