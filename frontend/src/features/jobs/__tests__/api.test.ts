import { beforeEach, describe, expect, it, vi } from "vitest";
import { makeCanonicalJob } from "../../../__tests__/componentTestFactories";
import { jobsApi } from "../api";

const requestMock = vi.hoisted(() => vi.fn());

vi.mock("../../../api/client", () => ({
  API_BASE: "http://jobs.test",
  queryString: (params: Record<string, unknown>) => {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== "") query.set(key, String(value));
    }
    const serialized = query.toString();
    return serialized ? `?${serialized}` : "";
  },
  request: requestMock,
}));

describe("jobsApi canonical contract", () => {
  beforeEach(() => requestMock.mockReset());

  it("owns the canonical job event stream URL", () => {
    expect(jobsApi.jobEventsUrl()).toBe("http://jobs.test/api/jobs/events");
  });

  it("passes canonical list filters to the server", async () => {
    requestMock.mockResolvedValue([]);

    await jobsApi.listJobs({ limit: 500, status: "completed_with_errors", job_kind: "copy_verify", root_id: "root-1" });

    expect(requestMock).toHaveBeenCalledWith(
      "/api/jobs?limit=500&status=completed_with_errors&job_kind=copy_verify&root_id=root-1",
    );
  });

  it("returns canonical control responses without a legacy projection", async () => {
    const paused = makeCanonicalJob({ status: "pausing" });
    requestMock.mockResolvedValue(paused);

    await expect(jobsApi.pauseJob(paused.job_id)).resolves.toBe(paused);
    expect(requestMock).toHaveBeenCalledWith(`/api/jobs/${paused.job_id}/pause`, {
      method: "POST",
      body: JSON.stringify({}),
    });
  });
});
