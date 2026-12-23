export type MockOptions = {
  desktop?: boolean;
  withJob?: boolean;
  withImageClusters?: boolean;
  nativeLutFailure?: boolean;
  withCopyJob?: boolean;
  withFailures?: boolean;
  multiJobEvents?: boolean;
  largeVideoProxyCache?: boolean;
};

export type MockJobStatus = "running" | "paused";
export type MockCopyJobStatus = "running" | "paused" | "cancelled" | "completed_with_errors";
export type MockFailureItem = {
  item_id: string;
  job_id: string;
  stage: string;
  status: "failed" | "cancelled" | "ignored" | "resolved";
  asset_id: string;
  relative_path: string;
  error_code: string;
  error_message: string;
  failure_category: string;
  severity: string;
  retryable: 0 | 1;
  requires_user_action: 0 | 1;
};

export type MockState = {
  assetUrls: string[];
  jobStatus: MockJobStatus | null;
  pauseCalls: number;
  resumeCalls: number;
  cleanupPlanCalls: number;
  cleanupExecuteCalls: number;
  storageSummaryCalls: number;
  storageHealthCalls: number;
  lutSaveCalls: number;
  copyJobsCalls: number;
  copyJobDetailCalls: number;
  copyPauseCalls: number;
  copyResumeCalls: number;
  copyCancelCalls: number;
  copyJobStatus: MockCopyJobStatus | null;
  withFailures: boolean;
  failureItems: MockFailureItem[];
  runtimeRetryCalls: number;
  runtimeResolveCalls: number;
  runtimeIgnoreCalls: number;
  lastRuntimeRetryPayload: { mode?: string; item_ids?: string[] } | null;
  withImageClusters: boolean;
  imageClusterCreateCalls: number;
  imageClusterGetCalls: number;
  imageClusterGroupCalls: number;
  imageClusterSingletonCalls: number;
  lastImageClusterPayload: Record<string, unknown> | null;
  fullPreviewRequests: Array<{ assetId: string; mode?: string }>;
  largeVideoProxyCache: boolean;
};

export function createMockState(options: MockOptions = {}): MockState {
  return {
    assetUrls: [],
    jobStatus: options.withJob ? (options.multiJobEvents ? "paused" : "running") : null,
    pauseCalls: 0,
    resumeCalls: 0,
    cleanupPlanCalls: 0,
    cleanupExecuteCalls: 0,
    storageSummaryCalls: 0,
    storageHealthCalls: 0,
    lutSaveCalls: 0,
    copyJobsCalls: 0,
    copyJobDetailCalls: 0,
    copyPauseCalls: 0,
    copyResumeCalls: 0,
    copyCancelCalls: 0,
    copyJobStatus: options.withCopyJob ? "running" : null,
    withFailures: Boolean(options.withFailures),
    failureItems: options.withFailures ? defaultFailureItems() : [],
    runtimeRetryCalls: 0,
    runtimeResolveCalls: 0,
    runtimeIgnoreCalls: 0,
    lastRuntimeRetryPayload: null,
    withImageClusters: Boolean(options.withImageClusters),
    imageClusterCreateCalls: 0,
    imageClusterGetCalls: 0,
    imageClusterGroupCalls: 0,
    imageClusterSingletonCalls: 0,
    lastImageClusterPayload: null,
    fullPreviewRequests: [],
    largeVideoProxyCache: Boolean(options.largeVideoProxyCache),
  };
}

function defaultFailureItems(): MockFailureItem[] {
  return [
    {
      item_id: "fail_retry_1",
      job_id: "job_fail_1",
      stage: "thumbnailing",
      status: "failed",
      asset_id: "img_1",
      relative_path: "Day1/image-a.jpg",
      error_code: "thumbnail_decode_failed",
      error_message: "Decoder crashed while reading embedded preview",
      failure_category: "decode",
      severity: "warning",
      retryable: 1,
      requires_user_action: 0,
    },
    {
      item_id: "fail_blocked_1",
      job_id: "job_fail_1",
      stage: "copy",
      status: "failed",
      asset_id: "img_2",
      relative_path: "Day1/image-b.jpg",
      error_code: "destination_conflict",
      error_message: "Destination already contains a different file",
      failure_category: "destination_conflict",
      severity: "error",
      retryable: 0,
      requires_user_action: 1,
    },
    {
      item_id: "fail_ignored_1",
      job_id: "job_fail_1",
      stage: "metadata",
      status: "ignored",
      asset_id: "raw_1",
      relative_path: "Day1/raw-file.arw",
      error_code: "unsupported_media",
      error_message: "Unsupported sidecar metadata format",
      failure_category: "unsupported_media",
      severity: "info",
      retryable: 1,
      requires_user_action: 0,
    },
    {
      item_id: "fail_cancelled_1",
      job_id: "job_fail_1",
      stage: "embedding",
      status: "cancelled",
      asset_id: "vid_1",
      relative_path: "Day2/clip.mp4",
      error_code: "worker_interrupted",
      error_message: "Previous local service stopped before this task finished",
      failure_category: "worker_interrupted",
      severity: "warning",
      retryable: 1,
      requires_user_action: 0,
    },
  ];
}
