import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { StorageSidebar } from "../components/StorageSidebar";
import { makeDiagnosticReport } from "./testFactories";

function makeSidebarProps() {
  return {
    diagnosticReport: makeDiagnosticReport({
      actions: [
        {
          action_id: "run_storage_maintenance",
          label: "运行存储维护",
          destructive: true,
          summary: "后端返回的长维护说明不应直接塞进按钮。",
          enabled: true,
        },
        {
          action_id: "cleanup_derived_data",
          label: "清理未使用缓存文件",
          destructive: true,
          summary: "后端返回的长缓存说明不应直接塞进按钮。",
          enabled: true,
        },
        {
          action_id: "delete_orphan_qdrant_collections",
          label: "删除孤儿 Qdrant collection",
          destructive: true,
          summary: "后端返回的长 Qdrant 说明不应直接塞进按钮。",
          enabled: true,
        },
        {
          action_id: "reset_model_cache",
          label: "重置模型缓存",
          destructive: true,
          summary: "后端返回的长模型说明不应直接塞进按钮。",
          enabled: true,
        },
      ],
    }),
    diagnosticSavedReport: null,
    diagnosticLoading: false,
    desktopStatus: null,
    onRefreshDiagnostics: vi.fn(),
    onDiagnosticPlan: vi.fn(),
    onSaveDiagnosticReport: vi.fn(),
    onOpenDiagnosticReports: vi.fn(),
  };
}

function renderSidebar() {
  const props = makeSidebarProps();
  return { props, view: render(<StorageSidebar {...props} />) };
}

describe("StorageSidebar action cards", () => {
  it("uses short stable labels and wrapping summaries for diagnostic actions", () => {
    const { props } = renderSidebar();

    expect(screen.getByText("维护数据库")).toBeTruthy();
    expect(screen.getByText("清理残留")).toBeTruthy();
    expect(screen.getByText("清理索引")).toBeTruthy();
    expect(screen.getByText("重置模型")).toBeTruthy();
    expect(screen.queryByText("删除孤儿 Qdrant collection")).toBeNull();
    expect(screen.getByText("删除未引用缓存和临时残留；保留正在使用的文件。")).toBeTruthy();

    fireEvent.click(screen.getByText("清理索引"));
    expect(props.onDiagnosticPlan).toHaveBeenCalledWith("delete_orphan_qdrant_collections");
  });

  it("keeps desktop service details compact", () => {
    const view = render(
      <StorageSidebar
        {...makeSidebarProps()}
        desktopStatus={{
          backend_port: 8001,
          qdrant_port: 6333,
          log_dir: "C:\\Mock\\RunLogs",
        }}
      />,
    );

    expect(screen.getByText("后端 8001")).toBeTruthy();
    expect(screen.getByText("Qdrant 6333")).toBeTruthy();
    expect(screen.getByText("日志路径")).toBeTruthy();
    expect(view.container.querySelector(".diagnostic-service-card code")?.textContent).toContain("RunLogs");
  });
});
