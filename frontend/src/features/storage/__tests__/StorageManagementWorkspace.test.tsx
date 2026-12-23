import { fireEvent, render, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { makeRoot } from "../../../__tests__/componentTestFactories";
import { StorageManagementWorkspace } from "../components/StorageManagementWorkspace";
import {
  makeCleanupPlan,
  makeDiagnosticPlan,
  makeDiagnosticReport,
  makeStorageHealth,
  makeStorageSummary,
} from "./testFactories";

afterEach(() => {
  vi.clearAllMocks();
});

function renderStorage(overrides = {}) {
  const props = {
    roots: [makeRoot(), makeRoot({ root_id: "root-2", display_name: "Second Root" })],
    selectedRootId: "root-1",
    selectedFolderPath: "Day1",
    cleanupTypes: ["thumbnails"],
    summary: makeStorageSummary(),
    health: makeStorageHealth(),
    plan: makeCleanupPlan(),
    diagnosticReport: makeDiagnosticReport(),
    diagnosticPlan: null,
    diagnosticSelectedItemIds: [],
    diagnosticSavedReport: null,
    diagnosticLoading: false,
    diagnosticExecuting: false,
    desktopStatus: null,
    archivePackagePlan: null,
    archivePackagePreflight: null,
    archivePackageLoading: false,
    onRootChange: vi.fn(),
    onFolderChange: vi.fn(),
    onToggleType: vi.fn(),
    onRefresh: vi.fn(),
    onPlan: vi.fn(),
    onExecute: vi.fn(),
    onRefreshDiagnostics: vi.fn(),
    onDiagnosticPlan: vi.fn(),
    onDiagnosticExecute: vi.fn(),
    onToggleDiagnosticItem: vi.fn(),
    onSaveDiagnosticReport: vi.fn(),
    onOpenDiagnosticReports: vi.fn(),
    onCreateArchivePackagePlan: vi.fn(),
    onExecuteArchivePackagePlan: vi.fn(),
    onRestorePreflight: vi.fn(),
    onError: vi.fn(),
    ...overrides,
  };
  return { props, view: render(<StorageManagementWorkspace {...props} />) };
}

describe("StorageManagementWorkspace component regressions", () => {
  it("keeps cleanup planning and execution controls reachable", async () => {
    const user = userEvent.setup();
    const { props, view } = renderStorage();
    const { container } = view;
    await user.click(container.querySelectorAll(".storage-tabs button")[3] as HTMLButtonElement);

    await user.selectOptions(container.querySelector(".storage-controls select") as HTMLSelectElement, "root-2");
    fireEvent.change(container.querySelector(".storage-controls input") as HTMLInputElement, { target: { value: "Day2" } });
    await user.click(container.querySelector(".cleanup-type-list input[type='checkbox']") as HTMLInputElement);
    const actionButtons = container.querySelectorAll(".storage-cleanup-panel .storage-actions button");
    await user.click(actionButtons[0] as HTMLButtonElement);
    await user.click(actionButtons[1] as HTMLButtonElement);
    await user.click(container.querySelector(".storage-header button") as HTMLButtonElement);

    expect(props.onRootChange).toHaveBeenCalledWith("root-2");
    expect(props.onFolderChange).toHaveBeenCalledWith("Day2");
    expect(props.onToggleType).toHaveBeenCalledWith("thumbnails");
    expect(props.onPlan).toHaveBeenCalledTimes(1);
    expect(props.onExecute).toHaveBeenCalledTimes(1);
    expect(props.onRefresh).toHaveBeenCalledTimes(1);
  });

  it("keeps cleanup status refresh visible when summary and health change", () => {
    const { props, view } = renderStorage();
    const nextSummary = makeStorageSummary({
      artifacts: {
        ...makeStorageSummary().artifacts,
        thumbnails: { files: 0, bytes: 0, assets: 0 },
      },
      embeddings: { points: 0, assets: 0 },
    });
    const nextHealth = makeStorageHealth({ thumbnails: 0, missing_thumbnails: 3, embeddings: 0, missing_embeddings: 3 });

    view.rerender(<StorageManagementWorkspace {...props} summary={nextSummary} health={nextHealth} plan={makeCleanupPlan({ status: "completed" })} />);

    expect(view.container.querySelector(".storage-health-panel")?.textContent).toContain("3");
    fireEvent.click(view.container.querySelectorAll(".storage-tabs button")[3] as HTMLButtonElement);
    expect(view.container.querySelector(".cleanup-plan-card")?.textContent).toContain("completed");
    expect(view.container.querySelector(".plan-review-details")?.textContent).toContain("Test Root");
    expect(view.container.querySelector(".plan-review-details")?.textContent).toContain("缩略图");
  });

  it("shows archive export planning and restore preflight controls", async () => {
    const user = userEvent.setup();
    const archivePackagePlan = {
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
      estimated_bytes: 1024,
      contents: [
        { category: "database", label: "SQLite 快照", files: 1, bytes: 512 },
        { category: "vectors", label: "Qdrant 向量快照", files: 1, bytes: 512, points: 8 },
      ],
      readiness: { status: "ok" },
      sevenzip: { available: true, path: "C:\\tools\\7zip\\7z.exe", source: "project", version: "7-Zip test", error: null },
      warnings: ["orphan_derived_files"],
      errors: [],
      can_execute: true,
      error_message: null,
    };
    const { props, view } = renderStorage({ archivePackagePlan });
    const { container } = view;

    await user.click(container.querySelectorAll(".storage-tabs button")[4] as HTMLButtonElement);
    expect(container.textContent).toContain("7z 导出包");
    expect(container.textContent).toContain("Qdrant 向量快照");
    expect(container.textContent).toContain("待执行");
    expect(container.textContent).toContain("7z / LZMA2 / 固实压缩");
    expect(container.textContent).toContain("存在未登记的派生缓存文件");
    expect(container.textContent).not.toContain("orphan_derived_files");
    expect(container.textContent).not.toContain("pending");
    expect(container.textContent).not.toContain("C:\\tools\\7zip\\7z.exe");
    expect(container.querySelector(".storage-workspace > .storage-controls")).toBeNull();
    expect(container.querySelector(".storage-header button")).toBeNull();

    await user.click(container.querySelector(".archive-export-panel .storage-actions button") as HTMLButtonElement);
    expect(props.onExecuteArchivePackagePlan).toHaveBeenCalledTimes(1);

    fireEvent.change(container.querySelector(".export-preflight-controls input") as HTMLInputElement, { target: { value: "C:\\exports\\archive_package.7z" } });
    await user.click(container.querySelector(".export-preflight-controls button") as HTMLButtonElement);
    expect(props.onRestorePreflight).toHaveBeenCalledWith("C:\\exports\\archive_package.7z");
  });

  it("keeps read-only diagnostic checks on overview instead of the action-plan tab", async () => {
    const user = userEvent.setup();
    const { view } = renderStorage({
      diagnosticReport: makeDiagnosticReport({
        checks: [
          {
            id: "backend.status",
            category: "Backend/API",
            label: "API 与运行配置",
            status: "ok",
            summary: "后端已解锁。",
            details: {},
            evidence: ["qdrant_collection=image_collection", "path=C:\\tools\\ffmpeg.exe", "db_bytes=2048"],
          },
          {
            id: "qdrant.collections",
            category: "Qdrant",
            label: "collection 与 SQLite 引用",
            status: "ok",
            summary: "Qdrant collection 与 SQLite 引用一致。",
            details: {},
            evidence: ["collections=1"],
          },
          {
            id: "video.native_worker",
            category: "Video",
            label: "native worker",
            status: "ok",
            summary: "native worker 可用。",
            details: {},
            evidence: ["C:\\tools\\native-worker.exe"],
          },
        ],
      }),
    });
    const { container } = view;

    expect(container.querySelector(".diagnostic-checks-section")?.textContent).toContain("诊断检查");
    expect(container.querySelector(".diagnostic-checks-section")?.textContent).toContain("后端/API");
    expect(container.querySelector(".diagnostic-checks-section")?.textContent).toContain("向量索引");
    expect(container.querySelector(".diagnostic-checks-section")?.textContent).toContain("视频能力");
    expect(container.querySelector(".diagnostic-checks-section")?.textContent).toContain("集合与 SQLite 引用");
    expect(container.querySelector(".diagnostic-checks-section")?.textContent).toContain("Qdrant 集合与 SQLite 引用一致。");
    expect(container.querySelector(".diagnostic-checks-section")?.textContent).toContain("原生视频 worker");
    expect(container.querySelector(".diagnostic-checks-section")?.textContent).not.toContain("Backend/API");
    expect(container.querySelector(".diagnostic-checks-section")?.textContent).not.toContain("collection 与 SQLite");
    expect(container.querySelector(".diagnostic-checks-section")?.textContent).not.toContain("native worker 可用。");
    expect(container.querySelector(".diagnostic-check > ul")).toBeNull();
    expect(container.querySelector(".diagnostic-check-details")?.textContent).toContain("详细参数");
    expect(container.querySelector(".diagnostic-check-details")?.textContent).toContain("Qdrant 集合");
    expect(container.querySelector(".diagnostic-check-details")?.textContent).toContain("路径");
    expect(container.querySelector(".diagnostic-check-details")?.textContent).toContain("数据库大小");
    expect(container.querySelector(".diagnostic-check-details")?.textContent).not.toContain("qdrant_collection=");
    expect(container.querySelector(".diagnostic-check-details")?.textContent).not.toContain("path=");
    expect(container.querySelector(".diagnostic-check-details")?.textContent).not.toContain("db_bytes=");

    await user.click(container.querySelectorAll(".storage-tabs button")[1] as HTMLButtonElement);

    expect(container.querySelector(".diagnostic-plan-empty")?.textContent).toContain("暂无执行计划");
    expect(container.querySelector(".diagnostic-checks-section")).toBeNull();
  });

  it("shows diagnostics status and path impact after a generated plan", async () => {
    const user = userEvent.setup();
    const { view } = renderStorage({ diagnosticPlan: makeDiagnosticPlan(), diagnosticSavedReport: { report_name: "r.json", report_path: "C:\\reports\\r.json", created_at: "2026-01-01 00:00:00" } });
    const { container } = view;

    await user.click(container.querySelectorAll(".storage-tabs button")[1] as HTMLButtonElement);

    expect(container.querySelector(".diagnostic-path-panel")?.textContent).toContain("orphan_collection");
    expect(container.querySelector(".storage-header button")).toBeNull();
  });

  it("opens the diagnostics result automatically when a new action plan arrives", async () => {
    const { props, view } = renderStorage({ diagnosticPlan: null });
    const { container } = view;

    expect(container.querySelector(".diagnostic-checks-section")?.textContent).toContain("诊断检查");

    view.rerender(<StorageManagementWorkspace {...props} diagnosticPlan={makeDiagnosticPlan({ plan_id: "diag-plan-next" })} />);

    await waitFor(() => {
      expect(container.querySelector(".diagnostic-path-panel")?.textContent).toContain("orphan_collection");
    });
    expect(container.querySelectorAll(".storage-tabs button")[1]?.className).toContain("active");

    view.rerender(
      <StorageManagementWorkspace
        {...props}
        diagnosticPlan={makeDiagnosticPlan({
          plan_id: "diag-plan-after-execute",
          action_id: "run_storage_maintenance",
          summary: "将压缩历史任务并整理 SQLite 空间；不会删除任何缓存文件或原始素材。",
          matched_items: 1,
          matched_bytes: 0,
          matched_types: [{ type: "job_history", label: "历史任务明细", items: 1, bytes: 0 }],
          matched_groups: [{ type: "storage_maintenance", type_label: "存储维护", folder_path: "", items: 1, bytes: 0 }],
          sample_paths: [],
        })}
      />,
    );

    await waitFor(() => {
      expect(container.querySelector(".diagnostic-path-panel")?.textContent).toContain("即将处理的维护项");
    });
    expect(container.querySelector(".diagnostic-path-panel")?.textContent).not.toContain("orphan_collection");
  });

  it("describes storage maintenance as maintenance items instead of asset paths", async () => {
    const user = userEvent.setup();
    const { view } = renderStorage({
      diagnosticPlan: makeDiagnosticPlan({
        action_id: "run_storage_maintenance",
        summary: "将压缩历史任务并整理 SQLite 空间；不会删除任何缓存文件或原始素材。",
        matched_items: 41,
        matched_bytes: 1024,
        matched_types: [
          { type: "job_history", label: "历史任务明细", items: 40, bytes: 0 },
          { type: "sqlite_wal", label: "SQLite WAL/SHM/free pages", items: 1, bytes: 1024 },
        ],
        matched_groups: [
          {
            type: "storage_maintenance",
            type_label: "存储维护",
            folder_path: "",
            items: 41,
            bytes: 1024,
          },
        ],
        sample_paths: [],
      }),
    });
    const { container } = view;

    await user.click(container.querySelectorAll(".storage-tabs button")[1] as HTMLButtonElement);

    const panelText = container.querySelector(".diagnostic-path-panel")?.textContent || "";
    expect(panelText).toContain("即将处理的维护项");
    expect(panelText).toContain("历史任务明细");
    expect(panelText).toContain("SQLite 日志与空闲页");
    expect(panelText).not.toContain("SQLite WAL/SHM/free pages");
    expect(panelText).not.toContain("item 明细");
    expect(panelText).not.toContain("相关缓存目录");
    expect(panelText).not.toContain("即将清理的素材原始路径");
  });

  it("describes diagnostic derived cleanup as unused files", async () => {
    const user = userEvent.setup();
    const { view } = renderStorage({
      diagnosticPlan: makeDiagnosticPlan({
        action_id: "cleanup_derived_data",
        summary: "将清理 SQLite 未引用的派生缓存残留；不会删除正常使用中的缓存或原始素材。",
        matched_items: 1,
        matched_bytes: 1024,
        matched_types: [{ type: "full_previews", label: "未引用预览文件", items: 1, bytes: 1024 }],
        matched_groups: [
          {
            type: "full_previews",
            type_label: "未引用预览文件",
            folder_path: "previews",
            items: 1,
            bytes: 1024,
            sample_artifact_paths: ["C:\\mock_cache\\derived\\previews\\orphan.jpg"],
          },
        ],
        sample_paths: ["C:\\mock_cache\\derived\\previews\\orphan.jpg"],
      }),
    });
    const { container } = view;

    await user.click(container.querySelectorAll(".storage-tabs button")[1] as HTMLButtonElement);

    const panelText = container.querySelector(".diagnostic-path-panel")?.textContent || "";
    expect(panelText).toContain("即将清理的未使用缓存文件");
    expect(panelText).toContain("未引用预览文件");
    expect(panelText).not.toContain("即将清理的素材原始路径");
  });

  it("shows model cache reset as one selectable cache unit without repeated internal paths", async () => {
    const user = userEvent.setup();
    const cachePath = "C:\\mock_cache\\openclip";
    const transnetPath = "C:\\mock_cache\\transnetv2";
    const { props, view } = renderStorage({
      diagnosticPlan: makeDiagnosticPlan({
        action_id: "reset_model_cache",
        summary: "将重置 1 个可选模型缓存单元；仅限允许的模型缓存路径。",
        matched_items: 1,
        matched_bytes: 1024,
        matched_types: [
          { type: "model_cache:openclip", label: "openclip 模型缓存", items: 1, bytes: 1024 },
          { type: "model_cache:transnetv2", label: "transnetv2 模型缓存", items: 0, bytes: 0 },
        ],
        matched_groups: [
          {
            type: "model_cache_entry",
            type_label: "laion/CLIP-ViT-bigG-14-laion2B-39B-b160k 缓存",
            item_id: "openclip:laion_CLIP-ViT-bigG-14-laion2B-39B-b160k",
            kind: "openclip",
            model_name: "laion/CLIP-ViT-bigG-14-laion2B-39B-b160k",
            parameter_count: 2539567105,
            folder_path: cachePath,
            delete_paths: [cachePath],
            exists: true,
            selectable: true,
            selected: true,
            items: 3,
            cache_files: 3,
            cache_links: 1,
            bytes: 1024,
            sample_artifact_paths: [cachePath],
            cache_file_samples: [
              { path: `${cachePath}\\blobs\\weights.bin`, kind: "file", bytes: 1024 },
              { path: `${cachePath}\\refs\\main`, kind: "file", bytes: 40 },
              { path: `${cachePath}\\revisions\\hash\\open_clip_model.safetensors`, kind: "link", bytes: 0 },
            ],
          },
          {
            type: "model_cache_entry",
            type_label: "TransNetV2 缓存",
            item_id: "transnetv2:TransNetV2",
            kind: "transnetv2",
            model_name: "TransNetV2",
            parameter_count: 7616258,
            folder_path: transnetPath,
            delete_paths: [transnetPath],
            exists: false,
            selectable: false,
            selected: false,
            items: 0,
            cache_files: 0,
            bytes: 0,
            sample_artifact_paths: [transnetPath],
          },
        ],
        sample_paths: [cachePath, transnetPath],
      }),
      diagnosticSelectedItemIds: ["openclip:laion_CLIP-ViT-bigG-14-laion2B-39B-b160k"],
    });
    const { container } = view;

    await user.click(container.querySelectorAll(".storage-tabs button")[1] as HTMLButtonElement);

    const panelText = container.querySelector(".diagnostic-path-panel")?.textContent || "";
    expect(container.querySelectorAll(".model-cache-impact-card")).toHaveLength(2);
    expect(panelText).toContain("laion/CLIP-ViT-bigG-14-laion2B-39B-b160k 缓存");
    expect(panelText).toContain("TransNetV2 缓存");
    expect(panelText).toContain("2.54B");
    expect(panelText).toContain("7.62M");
    expect(panelText).toContain("缓存位置");
    expect(panelText).toContain("内部 blob/ref/snapshot");
    expect(panelText).not.toContain("权重 blob 文件");
    expect(panelText).not.toContain("版本引用 refs");
    expect(panelText).not.toContain("snapshot 链接");
    expect(panelText).not.toContain("weights.bin");
    expect(container.querySelectorAll(".model-cache-file-card")).toHaveLength(0);
    expect(container.querySelector(".model-cache-path")?.tagName).toBe("DETAILS");
    expect(container.querySelector(".model-cache-path")?.hasAttribute("open")).toBe(false);
    expect(panelText.match(/C:\\mock_cache\\openclip/g) || []).toHaveLength(1);
    fireEvent.click(container.querySelector(".model-cache-option input") as HTMLInputElement);
    expect(props.onToggleDiagnosticItem).toHaveBeenCalledWith("openclip:laion_CLIP-ViT-bigG-14-laion2B-39B-b160k", false);
  });
});
