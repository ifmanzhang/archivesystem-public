import { beforeEach, describe, expect, it, vi } from "vitest";
import { diagnosticsApi } from "../api/diagnostics";
import { storageApi } from "../api/storage";
import type { DiagnosticReport } from "../models";

const requestMock = vi.hoisted(() => vi.fn());

vi.mock("../../../api/client", () => ({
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

describe("storage feature API contracts", () => {
  beforeEach(() => requestMock.mockReset());

  it("keeps summary and health scope in query parameters", async () => {
    requestMock.mockResolvedValue({});

    await storageApi.storageSummary("root-1", "Day 1");
    await storageApi.storageHealth("root-1", "Day 1");

    expect(requestMock).toHaveBeenNthCalledWith(1, "/api/storage/summary?root_id=root-1&folder_path=Day+1");
    expect(requestMock).toHaveBeenNthCalledWith(2, "/api/storage/health?root_id=root-1&folder_path=Day+1");
  });

  it("preserves cleanup, reconcile, and maintenance payloads", async () => {
    requestMock.mockResolvedValue({});

    await storageApi.createCleanupPlan({ root_id: "root-1", folder_path: "Day1", types: ["thumbnails"] });
    await storageApi.executeCleanupPlan({ plan_id: "plan-1", plan_hash: "hash-1" });
    await storageApi.storageReconcile({ verify_vectors: true, limit: 25 });
    await storageApi.runStorageMaintenance({ keep_recent_jobs: 40, vacuum: true });

    expect(requestMock).toHaveBeenNthCalledWith(1, "/api/storage/cleanup/plan", {
      method: "POST",
      body: JSON.stringify({ root_id: "root-1", folder_path: "Day1", types: ["thumbnails"] }),
    });
    expect(requestMock).toHaveBeenNthCalledWith(2, "/api/storage/cleanup/execute", {
      method: "POST",
      body: JSON.stringify({ plan_id: "plan-1", plan_hash: "hash-1" }),
    });
    expect(requestMock).toHaveBeenNthCalledWith(3, "/api/storage/reconcile?verify_vectors=true&limit=25");
    expect(requestMock).toHaveBeenNthCalledWith(4, "/api/storage/maintenance", {
      method: "POST",
      body: JSON.stringify({ keep_recent_jobs: 40, vacuum: true }),
    });
  });

  it("keeps archive package planning and restore preflight endpoints", async () => {
    requestMock.mockResolvedValue({});

    await storageApi.createArchivePackagePlan();
    await storageApi.executeArchivePackagePlan({ plan_id: "archive-1", plan_hash: "hash-1" });
    await storageApi.archivePackageRestorePreflight({ package_path: "C:/archive/package.7z" });

    expect(requestMock).toHaveBeenNthCalledWith(1, "/api/archive-packages/plan", {
      method: "POST",
      body: JSON.stringify({}),
    });
    expect(requestMock).toHaveBeenNthCalledWith(2, "/api/archive-packages/execute", {
      method: "POST",
      body: JSON.stringify({ plan_id: "archive-1", plan_hash: "hash-1" }),
    });
    expect(requestMock).toHaveBeenNthCalledWith(3, "/api/archive-packages/restore-preflight", {
      method: "POST",
      body: JSON.stringify({ package_path: "C:/archive/package.7z" }),
    });
  });

  it("keeps diagnostic report, plan, execute, and save requests", async () => {
    requestMock.mockResolvedValue({});
    const report = {
      generated_at: "2026-01-01",
      overall_status: "ok",
      checks: [],
      actions: [],
    } satisfies DiagnosticReport;

    await diagnosticsApi.diagnostics();
    await diagnosticsApi.createDiagnosticPlan("cleanup_derived_data", { root_id: "root-1" });
    await diagnosticsApi.executeDiagnosticPlan("cleanup_derived_data", {
      plan_id: "diag-1",
      plan_hash: "hash-1",
      selected_item_ids: ["item-1"],
    });
    await diagnosticsApi.saveDiagnosticReport({ report, desktop_status: { backend: "ok" } });

    expect(requestMock).toHaveBeenNthCalledWith(1, "/api/diagnostics");
    expect(requestMock).toHaveBeenNthCalledWith(2, "/api/diagnostics/actions/cleanup_derived_data/plan", {
      method: "POST",
      body: JSON.stringify({ root_id: "root-1" }),
    });
    expect(requestMock).toHaveBeenNthCalledWith(3, "/api/diagnostics/actions/cleanup_derived_data/execute", {
      method: "POST",
      body: JSON.stringify({ plan_id: "diag-1", plan_hash: "hash-1", selected_item_ids: ["item-1"] }),
    });
    expect(requestMock).toHaveBeenNthCalledWith(4, "/api/diagnostics/reports", {
      method: "POST",
      body: JSON.stringify({ report, desktop_status: { backend: "ok" } }),
    });
  });
});
