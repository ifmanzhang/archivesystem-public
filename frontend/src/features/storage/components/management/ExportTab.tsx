import { RefreshCw } from "lucide-react";
import { useState } from "react";
import { formatBytes } from "../../../../utils/formatting";
import type { ArchivePackagePlan, ArchivePackageRestorePreflight } from "../../models";
import { statusLabel } from "./statusLabels";

export function ExportTab({
  plan,
  preflight,
  loading,
  onCreatePlan,
  onExecute,
  onRestorePreflight,
}: {
  plan: ArchivePackagePlan | null;
  preflight: ArchivePackageRestorePreflight | null;
  loading: boolean;
  onCreatePlan: () => void;
  onExecute: () => void;
  onRestorePreflight: (packagePath: string) => void;
}) {
  const [packagePath, setPackagePath] = useState("");
  const canExecute = !!plan?.can_execute && !loading;
  return (
    <div className="storage-scroll-panel archive-export-panel">
      <section className="storage-cleanup-panel">
        <div className="storage-plan-head">
          <div>
            <strong>7z 导出包</strong>
            <p>打包 SQLite 快照、派生缓存、Qdrant 向量和配置/LUT，不包含原始素材。</p>
          </div>
          <button type="button" onClick={onCreatePlan} disabled={loading}>
            <RefreshCw size={15} />
            {loading ? "生成中..." : plan ? "重新生成计划" : "生成导出计划"}
          </button>
        </div>

        {plan ? (
          <>
            <div className="storage-summary-grid export-summary-grid">
              <ExportSummaryCard title="预计大小" value={formatBytes(plan.estimated_bytes)} />
              <ExportSummaryCard title="内容类别" value={`${plan.contents.length} 类`} />
              <ExportSummaryCard title="7zip" value={plan.sevenzip.available ? "可用" : "不可用"} detail={plan.sevenzip.source ? sevenZipSourceLabel(plan.sevenzip.source) : undefined} />
              <ExportSummaryCard title="加密" value={plan.encrypted ? "已加密" : "未加密"} detail={archiveEncryptionDetail(plan)} />
            </div>

            <div className="storage-health-panel">
              <strong>计划状态</strong>
              <div className="storage-health-grid">
                <span>状态：{archiveStatusLabel(plan.status)}</span>
                <span>压缩：{compressionLabel(plan.compression)}</span>
                <span>加密：{archiveEncryptionStatus(plan)}</span>
                <span>7zip：{plan.sevenzip.available ? "可用" : "不可用"}</span>
              </div>
              {plan.package_path && <p>输出：{plan.package_path}</p>}
            </div>

            <div className="storage-health-panel">
              <strong>包含内容</strong>
              <div className="storage-right-type-list">
                {plan.contents.map((item) => (
                  <div key={item.category}>
                    <span>{item.label}</span>
                    <strong>
                      {item.files} 项 / {formatBytes(item.bytes)}
                      {item.points ? ` / ${item.points} 点` : ""}
                    </strong>
                  </div>
                ))}
              </div>
            </div>

            {(plan.errors.length > 0 || plan.warnings.length > 0 || plan.error_message) && (
              <div className="storage-health-panel">
                <strong>提示</strong>
                {[...plan.errors, ...plan.warnings, plan.error_message].filter(Boolean).map((item) => (
                  <p key={String(item)}>{archivePackageMessageLabel(String(item))}</p>
                ))}
              </div>
            )}

            <div className="storage-actions">
              <button type="button" onClick={onExecute} disabled={!canExecute}>
                创建 7z 导出包
              </button>
            </div>
            {plan.report_path && <p>报告：{plan.report_path}</p>}
          </>
        ) : loading ? (
          <p>正在检查 SQLite、派生缓存、Qdrant 向量和 7zip 状态...</p>
        ) : (
          <p>尚未生成导出计划。</p>
        )}
      </section>

      <section className="storage-cleanup-panel">
        <div className="storage-plan-head">
          <div>
            <strong>恢复前预检</strong>
            <p>只读取导出包 manifest，检查完整性和兼容性，不执行恢复。</p>
          </div>
        </div>
        <div className="storage-controls export-preflight-controls">
          <label>
            <span>7z 包路径</span>
            <input value={packagePath} onChange={(event) => setPackagePath(event.target.value)} placeholder="archive_data/exports/archive_package_....7z" />
          </label>
          <button type="button" disabled={loading || !packagePath.trim()} onClick={() => onRestorePreflight(packagePath.trim())}>
            运行预检
          </button>
        </div>
        {preflight && (
          <div className="storage-health-panel">
            <strong>预检结果：{statusLabel[preflight.status] || preflight.status}</strong>
            <div className="storage-health-grid">
              <span>可读取 {preflight.readable ? "是" : "否"}</span>
              <span>兼容 {preflight.compatible ? "是" : "否"}</span>
              <span>加密 {preflight.encrypted ? archiveEncryptionModeLabel(preflight.encryption_mode) : "未加密"}</span>
            </div>
            {[...preflight.errors, ...preflight.warnings].map((item) => (
              <p key={item}>{archivePackageMessageLabel(item)}</p>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function ExportSummaryCard({ title, value, detail }: { title: string; value: string; detail?: string }) {
  return (
    <div className="storage-summary-card export-summary-card">
      <span>{title}</span>
      <strong>{value}</strong>
      {detail && <small>{detail}</small>}
    </div>
  );
}

function archiveStatusLabel(status: string) {
  switch (status) {
    case "pending":
      return "待执行";
    case "executing":
      return "创建中";
    case "completed":
      return "已完成";
    case "blocked":
      return "不可执行";
    case "failed":
      return "失败";
    case "expired":
      return "已过期";
    default:
      return status || "未知";
  }
}

function compressionLabel(value: string) {
  if (value === "7z-lzma2-solid") return "7z / LZMA2 / 固实压缩";
  return value || "未知";
}

function archiveEncryptionModeLabel(value: string) {
  if (value === "none") return "未加密";
  if (value === "7z-header") return "应用密钥加密";
  return value || "未知";
}

function archiveEncryptionStatus(plan: Pick<ArchivePackagePlan, "encrypted" | "encryption_mode">) {
  return plan.encrypted ? archiveEncryptionModeLabel(plan.encryption_mode) : "未加密（当前没有应用密钥）";
}

function archiveEncryptionDetail(plan: Pick<ArchivePackagePlan, "encrypted" | "encryption_mode">) {
  return plan.encrypted ? archiveEncryptionModeLabel(plan.encryption_mode) : "当前没有应用密钥";
}

function sevenZipSourceLabel(source: string) {
  switch (source) {
    case "env":
      return "来自环境变量";
    case "project":
      return "项目本地工具";
    case "path":
      return "系统 PATH";
    default:
      return source;
  }
}

function archivePackageMessageLabel(message: string) {
  switch (message) {
    case "orphan_derived_files":
      return "存在未登记的派生缓存文件；导出包只会包含正式登记、允许导出的缓存。";
    case "derived_artifacts":
      return "存在缺失、过期或未知类型的派生缓存记录，请先在诊断/清理中确认。";
    case "pending_transient_plans":
      return "存在尚未完成的清理或导入预检计划，建议先处理或等待过期。";
    case "duplicate_asset_indexes":
      return "发现旧的重复索引残留，不影响导出内容，但建议后续迁移清理。";
    case "qdrant_snapshot":
      return "Qdrant 向量状态需要复核，导出前请确认向量服务可用且数量一致。";
    case "database_integrity":
      return "SQLite 完整性检查未通过，导出被阻止。";
    case "7zip is not available":
      return "未找到可用的 7zip，请先安装项目本地 7zip 工具。";
    case "export readiness has blocking errors":
      return "导出准备度检查存在阻断错误，请先修复。";
    case "active jobs or plans exist":
      return "当前有运行中的任务或计划，完成后再创建导出包。";
    case "archive package does not exist":
      return "导出包路径不存在。";
    case "archive package manifest version differs from this app":
      return "导出包 manifest 版本与当前应用不同。";
    case "archive package is encrypted but no application key is available":
      return "导出包已加密，但当前应用没有可用密钥。";
    default:
      return message;
  }
}
