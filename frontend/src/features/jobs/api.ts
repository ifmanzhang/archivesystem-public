import type { CanonicalJob, CanonicalJobItem, CanonicalJobStatus, JobFailureSummary, JobRetryPlanPreview } from "./models";
import { API_BASE, queryString, request } from "../../api/client";

type RuntimeJobCreatePayload = {
  job_kind: string;
  phase?: string;
  root_id?: string | null;
  asset_id?: string | null;
  folder_path?: string | null;
  scope?: Record<string, unknown> | null;
  options?: Record<string, unknown> | null;
  total_items?: number;
  items?: Array<Record<string, unknown>>;
};

export type JobListParams = {
  limit?: number;
  status?: CanonicalJobStatus;
  job_kind?: string;
  root_id?: string;
};

export const jobsApi = {
  jobEventsUrl: () => `${API_BASE}/api/jobs/events`,
  createJob: (payload: RuntimeJobCreatePayload) =>
    request<CanonicalJob>("/api/jobs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listJobs: (params: JobListParams = {}) => request<CanonicalJob[]>(`/api/jobs${queryString(params)}`),
  getJob: (job_id: string) => request<CanonicalJob>(`/api/jobs/${job_id}`),
  listJobItems: (job_id: string, status = "") =>
    request<CanonicalJobItem[]>(`/api/jobs/${job_id}/items${status ? `?status=${encodeURIComponent(status)}` : ""}`),
  failureSummary: (job_id: string) => request<JobFailureSummary>(`/api/jobs/${job_id}/failure-summary`),
  retryPlan: (job_id: string) => request<JobRetryPlanPreview>(`/api/jobs/${job_id}/retry-plan`),
  retryJob: (job_id: string, payload: { mode?: string; item_ids?: string[]; force?: boolean; note?: string } = {}) =>
    request<CanonicalJob>(`/api/jobs/${job_id}/retry`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  ignoreJobItems: (job_id: string, item_ids: string[]) =>
    request<{ updated_items: number }>(`/api/jobs/${job_id}/items/ignore`, {
      method: "POST",
      body: JSON.stringify({ item_ids }),
    }),
  resolveJobItems: (job_id: string, item_ids: string[]) =>
    request<{ updated_items: number }>(`/api/jobs/${job_id}/items/resolve`, {
      method: "POST",
      body: JSON.stringify({ item_ids }),
    }),
  scanRoot: (root_id: string, include_jpegs = true) =>
    request<{ queued: boolean; root_id: string; job_id?: string }>("/api/scans", {
      method: "POST",
      body: JSON.stringify({ root_id, include_jpegs }),
    }),
  backfillMetadata: (root_id: string, folder_path = "") =>
    request<{ queued: boolean; root_id: string; job_id?: string }>("/api/metadata/backfill", {
      method: "POST",
      body: JSON.stringify({ root_id, folder_path }),
    }),
  backfillThumbnails: (root_id: string, force = false, folder_path = "", priority_asset_ids: string[] = []) =>
    request<{ queued: boolean; root_id: string; job_id?: string }>("/api/thumbnails/backfill", {
      method: "POST",
      body: JSON.stringify({ root_id, force, folder_path, priority_asset_ids }),
    }),
  backfillEmbeddings: (root_id: string, folder_path = "", priority_asset_ids: string[] = []) =>
    request<{ queued: boolean; root_id: string; job_id?: string }>("/api/index/backfill", {
      method: "POST",
      body: JSON.stringify({ root_id, folder_path, priority_asset_ids }),
    }),
  verifyEmbeddings: (payload: { root_id?: string; folder_path?: string; limit?: number } = {}) =>
    request<{ checked_embeddings: number; missing_vectors: number; updated_records: number }>("/api/index/verify", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  cancelJob: (job_id: string) =>
    request<CanonicalJob>(`/api/jobs/${job_id}/cancel`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  pauseJob: (job_id: string) =>
    request<CanonicalJob>(`/api/jobs/${job_id}/pause`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  resumeJob: (job_id: string) =>
    request<CanonicalJob>(`/api/jobs/${job_id}/resume`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
};
