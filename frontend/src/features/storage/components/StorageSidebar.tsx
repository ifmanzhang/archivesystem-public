import { AlertTriangle, CheckCircle2, Database, FileJson, Files, FolderOpen, RefreshCw, RotateCcw, Share2, XCircle } from "lucide-react";
import { runtime } from "../../../runtime";
import type { DiagnosticAction, DiagnosticCheck } from "../models";
import type { StorageSidebarProps } from "../presentationContracts";

const statusLabel = {
  ok: "正常",
  warning: "警告",
  error: "错误",
  unknown: "未知",
};

const fallbackActions: DiagnosticAction[] = [
  {
    action_id: "run_storage_maintenance",
    label: "运行存储维护",
    destructive: true,
    summary: "只压缩历史任务并整理 SQLite 空间。",
    enabled: true,
  },
  {
    action_id: "cleanup_derived_data",
    label: "清理未使用缓存文件",
    destructive: true,
    summary: "只清理 SQLite 未引用的缓存和临时残留。",
    enabled: true,
  },
  {
    action_id: "delete_orphan_qdrant_collections",
    label: "删除孤儿 Qdrant 集合",
    destructive: true,
    summary: "删除 SQLite 未引用的 Qdrant 集合。",
    enabled: true,
  },
  {
    action_id: "reset_model_cache",
    label: "重置模型缓存",
    destructive: true,
    summary: "删除允许目录内的 OpenCLIP 与 TransNetV2 模型缓存。",
    enabled: true,
  },
];

export function StorageSidebar({
  diagnosticReport,
  diagnosticSavedReport,
  diagnosticLoading,
  desktopStatus,
  onRefreshDiagnostics,
  onDiagnosticPlan,
  onSaveDiagnosticReport,
  onOpenDiagnosticReports,
}: StorageSidebarProps) {
  const actions = diagnosticReport?.actions?.length ? diagnosticReport.actions : fallbackActions;
  const savedPath = diagnosticSavedReport?.report_path || diagnosticReport?.report_path || "";
  return (
    <>
      <section className="diagnostic-rail-card diagnostic-status-panel">
        <div>
          <StatusIcon status={diagnosticReport?.overall_status || "unknown"} />
          <span className={`diagnostic-status-chip ${diagnosticReport?.overall_status || "unknown"}`}>
            {statusLabel[diagnosticReport?.overall_status || "unknown"]}
          </span>
          <strong>{diagnosticReport ? "当前诊断报告" : "尚未生成诊断报告"}</strong>
          {diagnosticReport && <span>生成时间 {formatDateText(diagnosticReport.generated_at)}</span>}
        </div>
        <div className="storage-actions">
          <button onClick={onRefreshDiagnostics} disabled={diagnosticLoading}>
            <RefreshCw size={15} />
            {diagnosticLoading ? "刷新中" : "刷新诊断"}
          </button>
          <button onClick={onSaveDiagnosticReport} disabled={!diagnosticReport || diagnosticLoading}>
            <FileJson size={15} />
            保存报告
          </button>
          {runtime.isDesktop() && (
            <button onClick={onOpenDiagnosticReports} disabled={!savedPath}>
              <FolderOpen size={15} />
              打开目录
            </button>
          )}
        </div>
      </section>

      {savedPath && <PathValueCard label="报告路径" value={savedPath} />}
      {desktopStatus && <DesktopServiceCard desktopStatus={desktopStatus} />}

      <section className="diagnostic-rail-card diagnostic-actions-panel">
        <header>
          <strong>可执行动作</strong>
          <span>先生成计划，再确认执行。</span>
        </header>
        <div className="diagnostic-action-grid">
          {actions.map((action) => {
            const copy = actionCopy(action);
            return (
              <button
                className="diagnostic-action-card"
                key={action.action_id}
                onClick={() => onDiagnosticPlan(action.action_id)}
                disabled={diagnosticLoading || action.enabled === false}
              >
                <span className="diagnostic-action-icon">
                  <ActionIcon actionId={action.action_id} />
                </span>
                <span className="diagnostic-action-body">
                  <span className="diagnostic-action-title-row">
                    <strong>{copy.title}</strong>
                    <em>{copy.badge}</em>
                  </span>
                  <small>{copy.summary}</small>
                </span>
              </button>
            );
          })}
        </div>
      </section>
    </>
  );
}

function ActionIcon({ actionId }: { actionId: string }) {
  if (actionId === "run_storage_maintenance") return <Database size={16} />;
  if (actionId === "cleanup_derived_data") return <Files size={16} />;
  if (actionId === "delete_orphan_qdrant_collections") return <Share2 size={16} />;
  if (actionId === "reset_model_cache") return <RotateCcw size={16} />;
  return <AlertTriangle size={16} />;
}

function actionCopy(action: DiagnosticAction) {
  if (action.action_id === "run_storage_maintenance") {
    return {
      title: "维护数据库",
      badge: "SQLite",
      summary: "压缩历史任务，整理 SQLite 空间；不删除缓存文件。",
    };
  }
  if (action.action_id === "cleanup_derived_data") {
    return {
      title: "清理残留",
      badge: "缓存",
      summary: "删除未引用缓存和临时残留；保留正在使用的文件。",
    };
  }
  if (action.action_id === "delete_orphan_qdrant_collections") {
    return {
      title: "清理索引",
      badge: "Qdrant",
      summary: "删除 SQLite 未引用的 Qdrant 集合。",
    };
  }
  if (action.action_id === "reset_model_cache") {
    return {
      title: "重置模型",
      badge: "模型",
      summary: "删除模型缓存目录；后续使用时重新下载或生成。",
    };
  }
  return {
    title: action.label,
    badge: action.destructive ? "需确认" : "只读",
    summary: action.summary,
  };
}

function PathValueCard({ label, value }: { label: string; value: string }) {
  return (
    <section className="diagnostic-rail-card diagnostic-report-path">
      <span>{label}</span>
      <code>{value}</code>
    </section>
  );
}

function DesktopServiceCard({ desktopStatus }: { desktopStatus: Record<string, unknown> }) {
  const backendPort = String(desktopStatus.backend_port || "-");
  const qdrantPort = String(desktopStatus.qdrant_port || "-");
  const logDir = String(desktopStatus.log_dir || "");
  return (
    <section className="diagnostic-rail-card diagnostic-service-card">
      <span>桌面服务</span>
      <div>
        <strong>后端 {backendPort}</strong>
        <strong>Qdrant {qdrantPort}</strong>
      </div>
      {logDir && (
        <details>
          <summary>日志路径</summary>
          <code>{logDir}</code>
        </details>
      )}
    </section>
  );
}

function StatusIcon({ status }: { status: DiagnosticCheck["status"] }) {
  if (status === "ok") return <CheckCircle2 size={15} />;
  if (status === "error") return <XCircle size={15} />;
  return <AlertTriangle size={15} />;
}

function formatDateText(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}
