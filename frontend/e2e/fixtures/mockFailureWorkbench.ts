import type { Route } from "@playwright/test";
import type { MockFailureItem, MockState } from "./mockState";

type JsonResponder = (body: unknown, statusCode?: number) => Promise<void>;

export function mockRuntimeFailureJobs(state: Pick<MockState, "failureItems">) {
  const failedItems = state.failureItems.filter((item) => item.status === "failed" || item.status === "cancelled");
  const resolvedItems = state.failureItems.filter((item) => item.status === "resolved");
  const skippedItems = state.failureItems.filter((item) => item.status === "ignored" || item.status === "cancelled");
  return [
    {
      job_id: "job_fail_1",
      job_kind: "thumbnail",
      status: failedItems.length ? "completed_with_errors" : "completed",
      phase: "completed",
      root_id: "root_1",
      asset_id: null,
      folder_path: "",
      scope_json: null,
      options_json: null,
      total_items: state.failureItems.length,
      processed_items: state.failureItems.length,
      success_items: resolvedItems.length,
      failed_items: failedItems.filter((item) => item.status === "failed").length,
      skipped_items: skippedItems.length,
      progress_json: null,
      retry_of_job_id: null,
      attempt_index: 1,
      retry_policy_json: null,
      error_code: null,
      error_message: null,
      failure_category: null,
      severity: null,
      retryable: 0,
      requires_user_action: 0,
      report_path: null,
      result_path: null,
      created_at: "2026-01-01 00:00:00",
      queued_at: "2026-01-01 00:00:00",
      started_at: "2026-01-01 00:00:01",
      paused_at: null,
      finished_at: "2026-01-01 00:00:02",
      last_heartbeat_at: "2026-01-01 00:00:02",
    },
  ];
}

export function mockRuntimeRetryJob() {
  return {
    ...mockRuntimeFailureJobs({ failureItems: [] })[0],
    job_id: "job_retry_1",
    status: "queued",
    phase: "queued",
    total_items: 2,
    processed_items: 0,
    success_items: 0,
    failed_items: 0,
    skipped_items: 0,
    retry_of_job_id: "job_fail_1",
    attempt_index: 2,
    finished_at: null,
  };
}

export function mockRuntimeFailureSummary(items: MockFailureItem[]) {
  const buckets = new Map<string, { bucket: string; status: string; retryable: boolean; requires_user_action: boolean; severity: string; count: number }>();
  for (const item of items) {
    const key = `${item.failure_category}:${item.status}:${item.retryable}:${item.requires_user_action}:${item.severity}`;
    const existing = buckets.get(key);
    if (existing) {
      existing.count += 1;
    } else {
      buckets.set(key, {
        bucket: item.failure_category || item.error_code || item.status,
        status: item.status,
        retryable: Boolean(item.retryable),
        requires_user_action: Boolean(item.requires_user_action),
        severity: item.severity,
        count: 1,
      });
    }
  }
  return {
    job_id: "job_fail_1",
    total_failed_items: items.filter((item) => item.status === "failed").length,
    retryable_items: items.filter((item) => (item.status === "failed" || item.status === "cancelled") && item.retryable).length,
    blocked_items: items.filter((item) => (item.status === "failed" || item.status === "cancelled") && !item.retryable).length,
    requires_user_action_items: items.filter((item) => item.requires_user_action).length,
    ignored_items: items.filter((item) => item.status === "ignored").length,
    resolved_items: items.filter((item) => item.status === "resolved").length,
    buckets: Array.from(buckets.values()),
  };
}

export async function routeRuntimeFailureApi(route: Route, state: MockState, url: URL, json: JsonResponder) {
  if (url.pathname === "/api/jobs/job_fail_1/failure-summary") {
    await json(mockRuntimeFailureSummary(state.failureItems));
    return true;
  }
  if (url.pathname === "/api/jobs/job_fail_1/items") {
    await json(state.failureItems);
    return true;
  }
  if (url.pathname === "/api/jobs/job_fail_1/retry") {
    state.runtimeRetryCalls += 1;
    state.lastRuntimeRetryPayload = route.request().postDataJSON() as { mode?: string; item_ids?: string[] };
    await json(mockRuntimeRetryJob());
    return true;
  }
  if (url.pathname === "/api/jobs/job_fail_1/items/resolve") {
    state.runtimeResolveCalls += 1;
    await updateFailureItemStatus(route, state, json, "resolved");
    return true;
  }
  if (url.pathname === "/api/jobs/job_fail_1/items/ignore") {
    state.runtimeIgnoreCalls += 1;
    await updateFailureItemStatus(route, state, json, "ignored");
    return true;
  }
  return false;
}

async function updateFailureItemStatus(route: Route, state: MockState, json: JsonResponder, status: "resolved" | "ignored") {
  const payload = route.request().postDataJSON() as { item_ids?: string[] };
  const itemIds = new Set(payload.item_ids || []);
  state.failureItems = state.failureItems.map((item) => (itemIds.has(item.item_id) ? { ...item, status } : item));
  await json({ updated_items: itemIds.size });
}
