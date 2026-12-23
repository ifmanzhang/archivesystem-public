import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useCopyVerify } from "../hooks/useCopyVerify";
import { makeCopyJob } from "./componentTestFactories";

const apiMocks = vi.hoisted(() => ({
  copyJobs: vi.fn(),
  copyJob: vi.fn(),
  createCopyJob: vi.fn(),
  pauseCopyJob: vi.fn(),
  resumeCopyJob: vi.fn(),
  cancelCopyJob: vi.fn(),
  pickDirectory: vi.fn(),
  runtimePickDirectories: vi.fn(),
  runtimePickDirectory: vi.fn(),
}));

vi.mock("../api", () => ({
  copyApi: {
    copyJobs: apiMocks.copyJobs,
    copyJob: apiMocks.copyJob,
    createCopyJob: apiMocks.createCopyJob,
    pauseCopyJob: apiMocks.pauseCopyJob,
    resumeCopyJob: apiMocks.resumeCopyJob,
    cancelCopyJob: apiMocks.cancelCopyJob,
  },
  systemApi: {
    pickDirectory: apiMocks.pickDirectory,
  },
}));

vi.mock("../runtime", () => ({
  runtime: {
    pickDirectories: apiMocks.runtimePickDirectories,
    pickDirectory: apiMocks.runtimePickDirectory,
  },
}));

describe("useCopyVerify", () => {
  beforeEach(() => {
    for (const mock of Object.values(apiMocks)) mock.mockReset();
    apiMocks.runtimePickDirectories.mockResolvedValue(null);
    apiMocks.runtimePickDirectory.mockResolvedValue(null);
    apiMocks.pickDirectory.mockResolvedValue({ path: "D:\\fallback" });
  });

  afterEach(() => {
    cleanup();
  });

  it("refreshes copy jobs and controls the selected job through copyApi", async () => {
    const running = makeCopyJob({ job_id: "copy-1", status: "running" });
    const paused = makeCopyJob({ job_id: "copy-1", status: "paused" });
    apiMocks.copyJobs.mockResolvedValue([running]);
    apiMocks.copyJob.mockResolvedValue(running);
    apiMocks.pauseCopyJob.mockResolvedValue(paused);
    apiMocks.resumeCopyJob.mockResolvedValue(running);
    apiMocks.cancelCopyJob.mockResolvedValue(makeCopyJob({ job_id: "copy-1", status: "cancelled" }));
    const setError = vi.fn();

    const { result } = renderHook(() => useCopyVerify({ active: true, setError }));
    await waitFor(() => expect(result.current.copyJobs).toHaveLength(1));

    await act(async () => {
      await result.current.refreshCopyJobs("copy-1");
    });
    await waitFor(() => expect(result.current.selectedCopyJob?.job_id).toBe("copy-1"));

    apiMocks.copyJob.mockResolvedValue(paused);
    await act(async () => {
      await result.current.controlCopyJob("pause");
    });
    await waitFor(() => expect(result.current.selectedCopyJob?.status).toBe("paused"));

    apiMocks.copyJob.mockResolvedValue(running);
    await act(async () => {
      await result.current.controlCopyJob("resume");
      await result.current.controlCopyJob("cancel");
    });

    expect(apiMocks.pauseCopyJob).toHaveBeenCalledWith("copy-1");
    expect(apiMocks.resumeCopyJob).toHaveBeenCalledWith("copy-1");
    expect(apiMocks.cancelCopyJob).toHaveBeenCalledWith("copy-1");
    expect(setError).not.toHaveBeenCalled();
  });

  it("does not resume terminal copy jobs", async () => {
    const terminal = makeCopyJob({ job_id: "copy-terminal", status: "completed_with_errors" });
    apiMocks.copyJobs.mockResolvedValue([terminal]);
    apiMocks.copyJob.mockResolvedValue(terminal);
    const { result } = renderHook(() => useCopyVerify({ active: false, setError: vi.fn() }));

    await act(async () => {
      await result.current.refreshCopyJobs("copy-terminal");
    });
    await act(async () => {
      await result.current.controlCopyJob("resume");
    });

    expect(apiMocks.resumeCopyJob).not.toHaveBeenCalled();
  });

  it("creates copy jobs with current form state and prefers runtime directory picking", async () => {
    const created = makeCopyJob({ job_id: "copy-created", status: "created" });
    apiMocks.copyJobs.mockResolvedValue([created]);
    apiMocks.copyJob.mockResolvedValue(created);
    apiMocks.createCopyJob.mockResolvedValue(created);
    apiMocks.runtimePickDirectories.mockResolvedValue({ paths: ["C:\\picked", "C:\\picked-2"] });

    const { result } = renderHook(() => useCopyVerify({ active: false, setError: vi.fn() }));

    await act(async () => {
      await result.current.addCopySourceFolder();
    });
    expect(result.current.copySourcePath).toBe("C:\\picked");
    expect(result.current.copySourcePaths).toEqual(["C:\\picked", "C:\\picked-2"]);
    expect(apiMocks.pickDirectory).not.toHaveBeenCalled();

    act(() => {
      result.current.setCopyDestinationPaths(["D:\\dest", "E:\\backup"]);
      result.current.setCopyAlgorithm("sha256");
    });

    await act(async () => {
      await result.current.createCopyJob();
    });

    expect(apiMocks.createCopyJob).toHaveBeenCalledWith({
      source_paths: ["C:\\picked", "C:\\picked-2"],
      destination_paths: ["D:\\dest", "E:\\backup"],
      algorithm: "sha256",
      copy_concurrency: 1,
      verify_concurrency: 1,
    });
    expect(result.current.selectedCopyJob?.job_id).toBe("copy-created");
  });
});
