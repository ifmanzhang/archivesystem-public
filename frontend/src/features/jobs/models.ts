export type CanonicalJobStatus =
  | "queued"
  | "running"
  | "pausing"
  | "paused"
  | "cancelling"
  | "completed"
  | "completed_with_errors"
  | "failed"
  | "cancelled"
  | "expired"
  | "blocked";

export type CanonicalJob = {
  job_id: string;
  job_kind: string;
  status: CanonicalJobStatus;
  phase: string;
  root_id?: string | null;
  asset_id?: string | null;
  folder_path?: string | null;
  scope_json?: string | null;
  options_json?: string | null;
  total_items: number;
  processed_items: number;
  success_items: number;
  failed_items: number;
  skipped_items: number;
  progress_json?: string | null;
  retry_of_job_id?: string | null;
  attempt_index: number;
  retry_policy_json?: string | null;
  error_code?: string | null;
  error_message?: string | null;
  failure_category?: string | null;
  severity?: string | null;
  retryable: number;
  requires_user_action: number;
  report_path?: string | null;
  result_path?: string | null;
  created_at?: string | null;
  queued_at?: string | null;
  started_at?: string | null;
  paused_at?: string | null;
  finished_at?: string | null;
  last_heartbeat_at?: string | null;
};

export type CanonicalJobItem = {
  item_id: string;
  job_id: string;
  stage: string;
  status: string;
  asset_id?: string | null;
  relative_path?: string | null;
  source_json?: string | null;
  attempt_index: number;
  total_units: number;
  processed_units: number;
  bytes_total: number;
  bytes_processed: number;
  error_code?: string | null;
  error_message?: string | null;
  failure_category?: string | null;
  severity?: string | null;
  retryable: number;
  requires_user_action: number;
  diagnostic_json?: string | null;
  created_at?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
};

export type JobFailureBucket = {
  bucket: string;
  status: string;
  retryable: boolean;
  requires_user_action: boolean;
  severity?: string | null;
  count: number;
};

export type JobFailureSummary = {
  job_id: string;
  total_failed_items: number;
  retryable_items: number;
  blocked_items: number;
  requires_user_action_items: number;
  ignored_items: number;
  resolved_items: number;
  buckets: JobFailureBucket[];
};

export type JobRetryPlanPreview = {
  source_job_id: string;
  status: string;
  mode: string;
  total_items: number;
  retryable_items: number;
  blocked_items: number;
  ignored_items: number;
  retryable_item_ids: string[];
  blocked_item_ids: string[];
  ignored_item_ids: string[];
};
