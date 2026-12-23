import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { StorageRightRailSummary } from "../components/StorageRightRailSummary";
import type { StorageManagementController } from "../hooks/useStorageManagement";
import { makeDiagnosticPlan } from "./testFactories";

afterEach(() => cleanup());

function makeStorageController(overrides: Partial<StorageManagementController> = {}): StorageManagementController {
  return {
    diagnosticPlan: null,
    diagnosticSelectedItemIds: [],
    cleanupPlan: null,
    diagnosticExecuting: false,
    executeDiagnosticPlan: vi.fn(),
    executeCleanupPlan: vi.fn(),
    ...overrides,
  } as StorageManagementController;
}

describe("StorageRightRailSummary", () => {
  it("shows archive package plans in the storage right rail", () => {
    const executeArchivePackagePlan = vi.fn();
    const { container } = render(
      <StorageRightRailSummary storage={makeStorageController({
          archivePackagePlan: {
            plan_id: "pkg-1",
            plan_hash: "hash-1",
            status: "pending",
            package_name: "archive_package.7z",
            package_path: "C:\\exports\\archive_package.7z",
            report_path: null,
            created_at: "2026-05-28 10:00:00",
            expires_at: "2026-05-28 10:30:00",
            encrypted: false,
            encryption_mode: "none",
            compression: "7z-lzma2-solid",
            estimated_bytes: 4096,
            contents: [
              { category: "database", label: "SQLite 快照", files: 1, bytes: 1024 },
              { category: "vectors", label: "Qdrant 向量快照", files: 1, bytes: 2048, points: 8 },
            ],
            readiness: { status: "ok" },
            sevenzip: { available: true, path: "C:\\tools\\7zip\\7z.exe", source: "project", version: "7-Zip test", error: null },
            warnings: [],
            errors: [],
            can_execute: true,
            error_message: null,
          },
          archivePackageLoading: false,
          executeArchivePackagePlan,
        })} />,
    );

    expect(screen.getByText("7z 导出包")).toBeTruthy();
    expect(container.textContent).toContain("待执行");
    expect(container.textContent).toContain("预计大小");
    expect(container.textContent).toContain("SQLite 快照");
    expect(container.textContent).toContain("Qdrant 向量快照");
    expect(container.textContent).not.toContain("暂无计划");
    screen.getByRole("button", { name: "创建 7z 导出包" }).click();
    expect(executeArchivePackagePlan).toHaveBeenCalledTimes(1);
  });

  it("shows reset-model plans by model instead of only aggregate item totals", () => {
    const { container } = render(
      <StorageRightRailSummary storage={makeStorageController({
          diagnosticPlan: makeDiagnosticPlan({
            action_id: "reset_model_cache",
            summary: "将重置 2 个模型缓存目录；仅限允许的模型缓存路径。",
            matched_items: 3,
            matched_bytes: 1024,
            matched_types: [
              { type: "model_cache:openclip", label: "openclip 模型缓存", items: 1, bytes: 1024 },
              { type: "model_cache:transnetv2", label: "transnetv2 模型缓存", items: 0, bytes: 0 },
            ],
            matched_groups: [
              {
                type: "model_cache_entry",
                type_label: "openclip 模型缓存",
                item_id: "openclip:item",
                parameter_count: 2539567105,
                selectable: true,
                items: 3,
                bytes: 1024,
              },
              {
                type: "model_cache_entry",
                type_label: "transnetv2 模型缓存",
                item_id: "transnetv2:item",
                parameter_count: 7616258,
                selectable: false,
                items: 0,
                bytes: 0,
              },
            ],
          }),
          diagnosticSelectedItemIds: ["openclip:item"],
        })} />,
    );

    expect(container.querySelectorAll(".storage-model-card")).toHaveLength(2);
    expect(screen.getByText("openclip 模型缓存")).toBeTruthy();
    expect(screen.getByText("transnetv2 模型缓存")).toBeTruthy();
    expect(screen.getByText("2.54B")).toBeTruthy();
    expect(screen.getByText("7.62M")).toBeTruthy();
    expect(screen.getByText("执行边界")).toBeTruthy();
    expect(container.textContent).not.toContain("模型明细");
    expect(container.textContent).not.toContain("匹配项目");
    expect(container.textContent).not.toContain("类型分布");
    expect(container.textContent).not.toContain("安全边界");
  });

  it("keeps diagnostic plan header readable and hides plan hash noise", () => {
    const { container } = render(
      <StorageRightRailSummary storage={makeStorageController({
          diagnosticPlan: makeDiagnosticPlan({
            action_id: "run_storage_maintenance",
            plan_hash: "abcdef1234567890",
            status: "pending",
            expires_at: "2026-01-01 01:00:00",
            matched_types: [{ type: "sqlite_wal", label: "SQLite WAL/SHM/free pages", items: 1, bytes: 1024 }],
          }),
        })} />,
    );

    expect(screen.getByText("维护数据库")).toBeTruthy();
    expect(container.textContent).toContain("待执行");
    expect(container.textContent).toContain("有效至");
    expect(container.textContent).toContain("SQLite 日志与空闲页");
    expect(container.textContent).not.toContain("pending");
    expect(container.textContent).not.toContain("abcdef");
    expect(container.textContent).not.toContain("SQLite WAL/SHM/free pages");
  });
});
