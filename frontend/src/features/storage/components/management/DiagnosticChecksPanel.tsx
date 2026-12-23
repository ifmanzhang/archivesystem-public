import { AlertTriangle, CheckCircle2, XCircle } from "lucide-react";
import { formatBytes } from "../../../../utils/formatting";
import type { DiagnosticCheck } from "../../models";
import { statusLabel } from "./statusLabels";

export function DiagnosticChecksPanel({
  groupedChecks,
}: {
  groupedChecks: Array<[string, DiagnosticCheck[]]>;
}) {
  return (
    <section className="diagnostic-checks-section">
      <header>
        <strong>诊断检查</strong>
        <span>只读体检结果，不属于待清理内容。</span>
      </header>
      {groupedChecks.length > 0 ? (
        <div className="diagnostic-checks-list">
          {groupedChecks.map(([category, checks]) => (
            <section className="diagnostic-category" key={category}>
              <header>
                <strong>{diagnosticCategoryLabel(category)}</strong>
                <span>{checks.length}</span>
              </header>
              <div>
                {checks.map((check) => (
                  <article className={`diagnostic-check ${check.status}`} key={check.id}>
                    <div>
                      <StatusIcon status={check.status} />
                      <strong>{diagnosticCheckLabel(check)}</strong>
                      <span>{statusLabel[check.status]}</span>
                    </div>
                    <p>{diagnosticCheckSummary(check.summary)}</p>
                    {check.evidence.length > 0 && (
                      <details className="diagnostic-check-details">
                        <summary>详细参数</summary>
                        <ul>
                          {check.evidence.slice(0, 4).map((item) => {
                            const evidence = formatDiagnosticEvidence(item);
                            return (
                              <li key={item}>
                                <strong>{evidence.label}</strong>
                                <span>{evidence.value}</span>
                              </li>
                            );
                          })}
                        </ul>
                      </details>
                    )}
                  </article>
                ))}
              </div>
            </section>
          ))}
        </div>
      ) : (
        <div className="plan-path-empty">尚未生成诊断检查结果。</div>
      )}
    </section>
  );
}


export function groupDiagnosticChecks(checks: DiagnosticCheck[]): Array<[string, DiagnosticCheck[]]> {
  const groups = new Map<string, DiagnosticCheck[]>();
  checks.forEach((check) => {
    const category = check.category || "Other";
    groups.set(category, [...(groups.get(category) || []), check]);
  });
  return Array.from(groups.entries());
}

const diagnosticEvidenceLabels: Record<string, string> = {
  backend_port: "后端端口",
  bind: "监听地址",
  builtin_lut_files: "内置 LUT 文件",
  collections: "Qdrant 集合数",
  count_errors: "计数错误",
  db_bytes: "数据库大小",
  desktop_backend_port: "桌面后端端口",
  desktop_qdrant_port: "桌面 Qdrant 端口",
  embedding_backend: "向量后端",
  failed_assets: "失败素材",
  files: "文件数",
  freelist_count: "空闲页数",
  job_items: "历史任务明细",
  log_dir: "日志路径",
  lut_files: "LUT 文件",
  missing_files: "缺失文件",
  missing_vectors: "缺失向量",
  model_id: "模型 ID",
  orphan_collections: "孤儿集合",
  path: "路径",
  qdrant_collection: "Qdrant 集合",
  qdrant_port: "Qdrant 端口",
  returncode: "退出码",
  rules: "规则数量",
  stale_locks_or_incomplete: "锁文件/不完整下载",
  unlocked: "解锁状态",
};

const diagnosticCategoryLabels: Record<string, string> = {
  "Backend/API": "后端/API",
  "Storage/SQLite": "存储/SQLite",
  Qdrant: "向量索引",
  Tools: "工具链",
  Models: "模型缓存",
  Video: "视频能力",
  Desktop: "桌面服务",
  Other: "其他",
};

const diagnosticCheckLabelAliases: Record<string, string> = {
  "collection 与 SQLite 引用": "集合与 SQLite 引用",
  "Qdrant collection 差异": "Qdrant 集合差异",
  "native worker": "原生视频 worker",
  "mpv 播放器": "MPV 播放器",
};

function diagnosticCategoryLabel(category: string) {
  return diagnosticCategoryLabels[category] || category;
}

function diagnosticCheckLabel(check: DiagnosticCheck) {
  return diagnosticCheckLabelAliases[check.label] || check.label;
}

function diagnosticCheckSummary(summary: string) {
  return summary
    .replaceAll("Qdrant collection", "Qdrant 集合")
    .replaceAll("孤儿 collection", "孤儿集合")
    .replaceAll(" collection", " 集合")
    .replaceAll("集合 与", "集合与")
    .replaceAll("native worker exe", "原生视频 worker 可执行文件")
    .replaceAll("native worker", "原生视频 worker")
    .replaceAll("mpv.exe", "MPV 可执行文件")
    .replaceAll("mpv 可用", "MPV 播放器可用")
    .replaceAll("backend", "后端");
}

function formatDiagnosticEvidence(raw: string) {
  const item = String(raw || "").trim();
  const separator = item.indexOf("=");
  if (separator > 0) {
    const key = item.slice(0, separator).trim();
    const value = item.slice(separator + 1).trim();
    return { label: diagnosticEvidenceLabels[key] || "参数", value: formatDiagnosticEvidenceValue(key, value) };
  }
  if (looksLikePath(item)) return { label: "路径", value: item };
  if (/^(ffmpeg|ffprobe)\s+version\b/i.test(item)) return { label: "版本", value: item };
  if (/^\d+(?:\.\d+)+$/.test(item)) return { label: "版本", value: item };
  if (item === "timeout") return { label: "状态", value: "检查超时" };
  if (item === "not configured") return { label: "状态", value: "未配置" };
  if (item === "mpv.exe not found") return { label: "状态", value: "未找到 MPV 可执行文件" };
  if (item === "version command ok") return { label: "状态", value: "版本检查通过" };
  if (/returncode=\d+/i.test(item)) return { label: "退出码", value: item.split("=").pop() || item };
  return { label: "信息", value: item };
}

function formatDiagnosticEvidenceValue(key: string, value: string) {
  if (key === "db_bytes") {
    const bytes = Number(value);
    return Number.isFinite(bytes) ? formatBytes(bytes) : value;
  }
  if (key === "path" || key === "log_dir") return value || "未配置";
  if (key === "embedding_backend") return value === "openclip" ? "OpenCLIP" : value;
  if (value === "true") return "是";
  if (value === "false") return "否";
  if (value === "None" || value === "null" || value === "undefined") return "无";
  return value;
}

function looksLikePath(value: string) {
  return /^[A-Za-z]:[\\/]/.test(value) || value.startsWith("/") || value.startsWith("\\\\");
}


function StatusIcon({ status }: { status: DiagnosticCheck["status"] }) {
  if (status === "ok") return <CheckCircle2 size={15} />;
  if (status === "error") return <XCircle size={15} />;
  return <AlertTriangle size={15} />;
}
