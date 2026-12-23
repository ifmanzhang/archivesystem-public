import type { CopyJob } from "../types";
import { request } from "./client";

export const copyApi = {
  copyJobs: () => request<CopyJob[]>("/api/jobs/copy-verify"),
  copyJob: (job_id: string) => request<CopyJob>(`/api/jobs/copy-verify/${job_id}`),
  createCopyJob: (payload: {
    source_path?: string;
    destination_path?: string;
    source_paths?: string[];
    destination_paths?: string[];
    algorithm?: string;
    copy_concurrency?: number;
    verify_concurrency?: number;
  }) =>
    request<CopyJob | CopyJob[]>("/api/jobs/copy-verify", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  pauseCopyJob: (job_id: string) =>
    request<CopyJob>(`/api/jobs/copy-verify/${job_id}/pause`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  resumeCopyJob: (job_id: string) =>
    request<CopyJob>(`/api/jobs/copy-verify/${job_id}/resume`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  cancelCopyJob: (job_id: string) =>
    request<CopyJob>(`/api/jobs/copy-verify/${job_id}/cancel`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
};
