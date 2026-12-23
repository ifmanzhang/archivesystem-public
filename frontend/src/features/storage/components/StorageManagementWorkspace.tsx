import { RefreshCw } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { FailureWorkbench } from "../../jobs";
import type { StorageManagementWorkspaceProps } from "../presentationContracts";
import { groupDiagnosticChecks } from "./management/DiagnosticChecksPanel";
import { DiagnosticsTab } from "./management/DiagnosticsTab";
import { ExportTab } from "./management/ExportTab";
import { StorageCleanupTab } from "./management/PlanManagementPanels";
import { StorageOverview } from "./management/StorageOverview";

type StorageTab = "overview" | "diagnostics" | "failures" | "cleanup" | "export";
export function StorageManagementWorkspace({
  roots,
  selectedRootId,
  selectedFolderPath,
  cleanupTypes,
  summary,
  health,
  plan,
  diagnosticReport,
  diagnosticPlan,
  diagnosticSelectedItemIds,
  archivePackagePlan,
  archivePackagePreflight,
  archivePackageLoading,
  onRootChange,
  onFolderChange,
  onToggleType,
  onRefresh,
  onPlan,
  onExecute,
  onToggleDiagnosticItem,
  onCreateArchivePackagePlan,
  onExecuteArchivePackagePlan,
  onRestorePreflight,
  onError,
}: StorageManagementWorkspaceProps) {
  const [activeTab, setActiveTab] = useState<StorageTab>("overview");
  const groupedChecks = useMemo(() => groupDiagnosticChecks(diagnosticReport?.checks || []), [diagnosticReport]);
  const diagnosticPlanKey = diagnosticPlan ? `${diagnosticPlan.plan_id}:${diagnosticPlan.action_id}:${diagnosticPlan.status || "pending"}` : "";

  useEffect(() => {
    if (diagnosticPlanKey) setActiveTab("diagnostics");
  }, [diagnosticPlanKey]);

  return (
    <section className="storage-workspace">
      <header className="storage-header">
        <div>
          <strong>数据管理</strong>
          <span>集中管理派生数据、索引健康、诊断报告、确认式清理和导出包。</span>
        </div>
        {(activeTab === "overview" || activeTab === "cleanup") && (
          <button onClick={onRefresh}>
            <RefreshCw size={15} />
            刷新摘要
          </button>
        )}
      </header>

      <div className="storage-tabs" role="tablist" aria-label="数据管理视图">
        {[
          ["overview", "概览"],
          ["diagnostics", "诊断"],
          ["failures", "失败"],
          ["cleanup", "清理"],
          ["export", "导出"],
        ].map(([value, label]) => (
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === value}
            className={activeTab === value ? "active" : ""}
            key={value}
            onClick={() => setActiveTab(value as StorageTab)}
          >
            {label}
          </button>
        ))}
      </div>

      {activeTab !== "export" && (
        <div className="storage-controls">
          <label>
            <span>素材目录</span>
            <select value={selectedRootId} onChange={(event) => onRootChange(event.target.value)}>
              <option value="">全部目录</option>
              {roots.map((root) => (
                <option value={root.root_id} key={root.root_id}>
                  {root.display_name}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>子目录</span>
            <input value={selectedFolderPath} onChange={(event) => onFolderChange(event.target.value)} placeholder="例如 Day1 或 2026/ProjectA" />
          </label>
        </div>
      )}

      <div className={`storage-content ${activeTab}`}>
        {activeTab === "overview" && (
          <div className="storage-scroll-panel">
            <StorageOverview summary={summary} health={health} groupedChecks={groupedChecks} />
          </div>
        )}
        {activeTab === "diagnostics" && (
          <DiagnosticsTab
            plan={diagnosticPlan}
            planKey={diagnosticPlanKey}
            selectedItemIds={diagnosticSelectedItemIds}
            onToggleItem={onToggleDiagnosticItem}
          />
        )}
        {activeTab === "failures" && (
          <div className="storage-scroll-panel">
            <FailureWorkbench selectedRootId={selectedRootId} onError={onError} />
          </div>
        )}
        {activeTab === "cleanup" && (
          <div className="storage-scroll-panel">
            <StorageCleanupTab
              cleanupTypes={cleanupTypes}
              plan={plan}
              onToggleType={onToggleType}
              onPlan={onPlan}
              onExecute={onExecute}
            />
          </div>
        )}
        {activeTab === "export" && (
          <ExportTab
            plan={archivePackagePlan}
            preflight={archivePackagePreflight}
            loading={archivePackageLoading}
            onCreatePlan={onCreateArchivePackagePlan}
            onExecute={onExecuteArchivePackagePlan}
            onRestorePreflight={onRestorePreflight}
          />
        )}
      </div>
    </section>
  );
}
