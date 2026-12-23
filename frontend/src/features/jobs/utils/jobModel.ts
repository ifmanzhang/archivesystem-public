import type { CanonicalJob, CanonicalJobStatus } from "../models";

export const ACTIVE_JOB_STATUSES = new Set<CanonicalJobStatus>(["queued", "running", "pausing", "paused", "cancelling"]);
export const TERMINAL_JOB_STATUSES = new Set<CanonicalJobStatus>([
  "completed",
  "completed_with_errors",
  "failed",
  "cancelled",
  "expired",
  "blocked",
]);

const INTERACTIVE_JOB_KINDS = new Set(["scan", "metadata", "thumbnail", "embedding", "video", "image_cluster", "copy_verify"]);

type JobWithStatus = Pick<CanonicalJob, "status">;
type ControllableJob = Pick<CanonicalJob, "job_kind" | "status">;

export function isActiveJob(job: JobWithStatus) {
  return ACTIVE_JOB_STATUSES.has(job.status);
}

export function isTerminalJob(job: JobWithStatus) {
  return TERMINAL_JOB_STATUSES.has(job.status);
}

export function supportsInteractiveJobControl(job: Pick<CanonicalJob, "job_kind">) {
  return INTERACTIVE_JOB_KINDS.has(job.job_kind);
}

export function canPauseJob(job: ControllableJob) {
  return supportsInteractiveJobControl(job) && (job.status === "queued" || job.status === "running");
}

export function canResumeJob(job: ControllableJob) {
  return supportsInteractiveJobControl(job) && (job.status === "pausing" || job.status === "paused");
}

export function canCancelJob(job: ControllableJob) {
  return supportsInteractiveJobControl(job) && ["queued", "running", "pausing", "paused"].includes(job.status);
}

export function safeJsonObject(value: string | null | undefined): Record<string, unknown> {
  if (!value) return {};
  try {
    const parsed: unknown = JSON.parse(value);
    return parsed !== null && typeof parsed === "object" && !Array.isArray(parsed) ? (parsed as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

export function activeJobsForRoot(jobs: CanonicalJob[], rootId: string) {
  const activeJobs = jobs.filter(isActiveJob);
  return rootId ? activeJobs.filter((job) => job.root_id === rootId) : activeJobs;
}
