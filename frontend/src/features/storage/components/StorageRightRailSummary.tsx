import { Database } from "lucide-react";
import { PanelHeader } from "../../../components/PanelHeader";
import { formatBytes, formatDate } from "../../../utils/formatting";
import type { ArchivePackagePlan, CleanupPlan, DiagnosticActionPlan } from "../models";
import type { StorageRightRailSummaryProps } from "../presentationContracts";

export function StorageRightRailSummary({ storage }: StorageRightRailSummaryProps) {
  return (
    <div className={["right-panel-content storage-right-summary", storage.diagnosticPlan ? "diagnostic-plan-card" : ""].filter(Boolean).join(" ")}>
      <PanelHeader icon={<Database size={15} />} title="数据计划" />
      <StoragePlanSummary storage={storage} />
    </div>
  );
}

function StoragePlanSummary({ storage }: StorageRightRailSummaryProps) {
  if (storage.diagnosticPlan) {
    const modelReset = storage.diagnosticPlan.action_id === "reset_model_cache";
    const selectedCount = modelReset ? selectedModelCacheGroups(storage.diagnosticPlan, storage.diagnosticSelectedItemIds).length : 0;
    return (
      <PlanSummaryBlock
        title={diagnosticActionTitle(storage.diagnosticPlan)}
        subtitle={planSubtitle(storage.diagnosticPlan.status || "pending", storage.diagnosticPlan.expires_at)}
        summary={displayPlanSummary(storage.diagnosticPlan.summary)}
        metrics={modelReset ? modelResetMetrics(storage.diagnosticPlan, selectedCount) : diagnosticMetrics(storage.diagnosticPlan)}
        metricsTitle={modelReset ? "执行边界" : "匹配项目"}
        primaryTypes={modelReset ? storage.diagnosticPlan.matched_groups || [] : []}
        selectedItemIds={storage.diagnosticSelectedItemIds}
        types={modelReset ? [] : storage.diagnosticPlan.matched_types || []}
        executeLabel={storage.diagnosticExecuting ? "执行中" : "确认执行计划"}
        executeDisabled={storage.diagnosticExecuting || (storage.diagnosticPlan.status || "pending") !== "pending" || (modelReset && selectedCount === 0)}
        onExecute={storage.executeDiagnosticPlan}
      />
    );
  }
  if (storage.archivePackagePlan) {
    const plan = storage.archivePackagePlan;
    return (
      <PlanSummaryBlock
        title="7z 导出包"
        subtitle={planSubtitle(plan.status, plan.expires_at)}
        summary="打包 SQLite 快照、派生缓存、Qdrant 向量和配置/LUT，不包含原始素材。"
        metrics={archivePackageMetrics(plan)}
        types={archivePackageTypes(plan)}
        executeLabel={storage.archivePackageLoading ? "创建中" : plan.status === "completed" ? "已创建导出包" : "创建 7z 导出包"}
        executeDisabled={storage.archivePackageLoading || !plan.can_execute}
        onExecute={storage.executeArchivePackagePlan}
      />
    );
  }
  if (storage.archivePackageLoading) {
    return (
      <section className="storage-right-card">
        <strong>正在生成导出计划</strong>
        <p className="muted">正在检查 SQLite、派生缓存、Qdrant 向量和 7zip 状态。</p>
      </section>
    );
  }
  if (storage.cleanupPlan) {
    return (
      <PlanSummaryBlock
        title={`清理计划 ${storage.cleanupPlan.status}`}
        subtitle={planSubtitle(storage.cleanupPlan.status, storage.cleanupPlan.expires_at)}
        summary="清理当前数据管理范围内已选择类型的派生数据。"
        metrics={cleanupMetrics(storage.cleanupPlan)}
        types={storage.cleanupPlan.matched_types || []}
        executeLabel="执行确认计划"
        executeDisabled={storage.cleanupPlan.status !== "pending"}
        onExecute={storage.executeCleanupPlan}
      />
    );
  }
  return (
    <section className="storage-right-card">
      <strong>暂无计划</strong>
      <p className="muted">在“诊断”或“清理”里先生成计划。匹配项目和类型分布会显示在这里。</p>
    </section>
  );
}

function PlanSummaryBlock({
  title,
  subtitle,
  summary,
  metrics,
  metricsTitle = "匹配项目",
  primaryTypes = [],
  selectedItemIds = [],
  types,
  executeLabel,
  executeDisabled,
  onExecute,
}: {
  title: string;
  subtitle: string;
  summary: string;
  metrics: Array<{ label: string; value: string }>;
  metricsTitle?: string;
  primaryTypes?: Array<{ type: string; type_label?: string; label?: string; item_id?: string; parameter_count?: number | null; selectable?: boolean; items: number; bytes: number }>;
  selectedItemIds?: string[];
  types: Array<{ type: string; label?: string; items: number; bytes: number }>;
  executeLabel: string;
  executeDisabled: boolean;
  onExecute: () => void;
}) {
  return (
    <>
      <section className="storage-right-card storage-plan-head diagnostic-plan-card">
        <strong>{title}</strong>
        <span>{subtitle}</span>
        <p>{displayPlanSummary(summary)}</p>
      </section>
      {primaryTypes.map((item) => (
        <section className={["storage-right-card", "storage-model-card", item.item_id && selectedItemIds.includes(item.item_id) ? "selected" : "", item.selectable === false ? "disabled" : ""].filter(Boolean).join(" ")} key={item.item_id || item.type}>
          <span>模型缓存</span>
          <strong>{item.type_label || item.label || item.type}</strong>
          <div>
            <span>参数量</span>
            <strong>{formatParameters(item.parameter_count)}</strong>
          </div>
          <div>
            <span>缓存文件/链接</span>
            <strong>{formatCount(item.items)} 项</strong>
          </div>
          <div>
            <span>占用空间</span>
            <strong>{formatBytes(item.bytes)}</strong>
          </div>
          <div>
            <span>将执行</span>
            <strong>{item.item_id && selectedItemIds.includes(item.item_id) ? "会删除" : "不删除"}</strong>
          </div>
        </section>
      ))}
      <section className="storage-right-card">
        <strong>{metricsTitle}</strong>
        <div className="storage-right-metrics">
          {metrics.map((metric) => (
            <div key={metric.label}>
              <span>{metric.label}</span>
              <strong>{metric.value}</strong>
            </div>
          ))}
        </div>
      </section>
      {types.length > 0 && (
        <section className="storage-right-card">
          <strong>类型分布</strong>
          <div className="storage-right-type-list">
            {types.map((item) => (
              <div key={item.type}>
                <span>{planTypeLabel(item)}</span>
                <strong>
                  {formatCount(item.items)} 项{item.bytes ? ` / ${formatBytes(item.bytes)}` : ""}
                </strong>
              </div>
            ))}
          </div>
        </section>
      )}
      <section className="storage-right-card">
        <button className="danger" onClick={onExecute} disabled={executeDisabled}>
          {executeLabel}
        </button>
      </section>
    </>
  );
}

function diagnosticMetrics(plan: DiagnosticActionPlan) {
  return [
    { label: "项目", value: formatCount(plan.matched_items) },
    { label: "大小", value: formatBytes(plan.matched_bytes) },
    { label: "性质", value: diagnosticActionNature(plan) },
    { label: "原始素材", value: plan.will_delete_original_media ? "会删除" : "不删除" },
  ];
}

function modelResetMetrics(plan: DiagnosticActionPlan, selectedCount: number) {
  const modelCount = plan.matched_groups?.length || 0;
  return [
    { label: "模型", value: `${formatCount(modelCount)} 个` },
    { label: "已选", value: `${formatCount(selectedCount)} 个` },
    { label: "性质", value: diagnosticActionNature(plan) },
    { label: "原始素材", value: plan.will_delete_original_media ? "会删除" : "不删除" },
  ];
}

function diagnosticActionTitle(plan: DiagnosticActionPlan) {
  switch (plan.action_id) {
    case "run_storage_maintenance":
      return "维护数据库";
    case "cleanup_derived_data":
      return "清理残留";
    case "delete_orphan_qdrant_collections":
      return "清理索引";
    case "reset_model_cache":
      return "重置模型";
    default:
      return plan.action_id;
  }
}

function planSubtitle(status: string, expiresAt: string) {
  const statusText =
    status === "pending"
      ? "待执行"
      : status === "completed"
        ? "已完成"
        : status === "expired"
          ? "已过期"
          : status === "executing"
            ? "执行中"
            : status === "blocked"
              ? "不可执行"
              : status === "failed"
                ? "失败"
                : status || "未知状态";
  return `${statusText} · 有效至 ${formatDate(expiresAt)}`;
}

function planTypeLabel(item: { type: string; label?: string }) {
  if (item.type === "sqlite_wal") return "SQLite 日志与空闲页";
  if (item.type === "job_history") return "历史任务明细";
  return item.label || item.type;
}

function displayPlanSummary(summary: string) {
  return summary.replaceAll("Qdrant collection", "Qdrant 集合").replaceAll("孤儿 collection", "孤儿集合");
}

function diagnosticActionNature(plan: DiagnosticActionPlan) {
  switch (plan.action_id) {
    case "run_storage_maintenance":
      return "存储维护";
    case "cleanup_derived_data":
      return "未使用缓存清理";
    case "delete_orphan_qdrant_collections":
      return "索引清理";
    case "reset_model_cache":
      return "模型缓存重置";
    default:
      return plan.destructive ? "清理派生/缓存" : "只读";
  }
}

function cleanupMetrics(plan: CleanupPlan) {
  return [
    { label: "素材", value: formatCount(plan.matched_assets) },
    { label: "派生文件", value: `${formatCount(plan.artifact_files)} / ${formatBytes(plan.artifact_bytes)}` },
    { label: "向量点", value: formatCount(plan.embedding_points) },
    { label: "历史任务", value: formatCount(plan.scan_jobs) },
  ];
}

function archivePackageMetrics(plan: ArchivePackagePlan) {
  return [
    { label: "预计大小", value: formatBytes(plan.estimated_bytes) },
    { label: "内容类别", value: `${formatCount(plan.contents.length)} 类` },
    { label: "7zip", value: plan.sevenzip.available ? "可用" : "不可用" },
    { label: "加密", value: plan.encrypted ? archiveEncryptionModeLabel(plan.encryption_mode) : "未加密" },
  ];
}

function archivePackageTypes(plan: ArchivePackagePlan) {
  return plan.contents.map((item) => ({
    type: item.category,
    label: item.label,
    items: item.points || item.files,
    bytes: item.bytes,
  }));
}

function archiveEncryptionModeLabel(value: string) {
  if (value === "7z-header") return "应用密钥加密";
  if (value === "none") return "未加密";
  return value || "未知";
}

function formatCount(value: number | null | undefined) {
  return (value || 0).toLocaleString();
}

function formatParameters(value: number | null | undefined) {
  if (!value) return "未知";
  if (value >= 1_000_000_000) return `${(value / 1_000_000_000).toFixed(2)}B`;
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  return value.toLocaleString();
}

function selectedModelCacheGroups(plan: DiagnosticActionPlan, selectedItemIds: string[]) {
  return (plan.matched_groups || []).filter((group) => group.item_id && selectedItemIds.includes(group.item_id));
}
