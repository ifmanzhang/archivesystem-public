import { AlertTriangle, Ban, CheckCircle2, Download, RefreshCw, RotateCcw } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { jobsApi } from "../api";
import type { CanonicalJob, CanonicalJobItem, CanonicalJobStatus, JobFailureSummary } from "../models";

export type FailureWorkbenchProps = {
  selectedRootId: string;
  onError: (message: string) => void;
};

const FAILURE_ITEM_STATUSES = new Set(["failed", "cancelled", "ignored", "resolved"]);
const FAILURE_JOB_STATUSES: CanonicalJobStatus[] = ["failed", "completed_with_errors", "cancelled", "blocked", "expired"];

export function FailureWorkbench({ selectedRootId, onError }: FailureWorkbenchProps) {
  const [jobs, setJobs] = useState<CanonicalJob[]>([]);
  const [selectedJobId, setSelectedJobId] = useState("");
  const [summary, setSummary] = useState<JobFailureSummary | null>(null);
  const [items, setItems] = useState<CanonicalJobItem[]>([]);
  const [selectedItemIds, setSelectedItemIds] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);

  const failedJobs = useMemo(
    () =>
      jobs.filter((job) => {
        return job.failed_items > 0 || FAILURE_JOB_STATUSES.includes(job.status);
      }),
    [jobs],
  );
  const selectedJob = failedJobs.find((job) => job.job_id === selectedJobId) || failedJobs[0] || null;
  const actionableItems = items.filter((item) => item.status === "failed" || item.status === "cancelled");
  const selectedActionableIds = selectedItemIds.filter((itemId) => actionableItems.some((item) => item.item_id === itemId && Boolean(item.retryable)));

  const loadJobDetails = useCallback(
    async (jobId: string) => {
      const [nextSummary, nextItems] = await Promise.all([jobsApi.failureSummary(jobId), jobsApi.listJobItems(jobId)]);
      setSummary(nextSummary);
      setItems(nextItems.filter((item) => FAILURE_ITEM_STATUSES.has(item.status)));
      setSelectedItemIds([]);
    },
    [],
  );

  const refresh = useCallback(
    async (preferredJobId = "") => {
      setBusy(true);
      try {
        const nextJobs = await loadFailureJobs(selectedRootId);
        setJobs(nextJobs);
        const nextFailedJobs = nextJobs.filter((job) => {
          return job.failed_items > 0 || FAILURE_JOB_STATUSES.includes(job.status);
        });
        const nextSelected = nextFailedJobs.find((job) => job.job_id === preferredJobId) || nextFailedJobs[0] || null;
        setSelectedJobId(nextSelected?.job_id || "");
        if (nextSelected) {
          await loadJobDetails(nextSelected.job_id);
        } else {
          setSummary(null);
          setItems([]);
          setSelectedItemIds([]);
        }
      } catch (err) {
        onError(err instanceof Error ? err.message : "失败工作台刷新失败");
      } finally {
        setBusy(false);
      }
    },
    [loadJobDetails, onError, selectedRootId],
  );

  useEffect(() => {
    void refresh("");
  }, [refresh, selectedRootId]);

  async function selectJob(jobId: string) {
    setSelectedJobId(jobId);
    setBusy(true);
    try {
      await loadJobDetails(jobId);
    } catch (err) {
      onError(err instanceof Error ? err.message : "失败明细加载失败");
    } finally {
      setBusy(false);
    }
  }

  async function retry(mode: "retry_all_retryable" | "retry_selected") {
    if (!selectedJob) return;
    const item_ids = mode === "retry_selected" ? selectedActionableIds : undefined;
    if (mode === "retry_selected" && !item_ids?.length) return;
    setBusy(true);
    try {
      const retryJob = await jobsApi.retryJob(selectedJob.job_id, { mode, item_ids });
      await refresh(retryJob.job_id);
    } catch (err) {
      onError(err instanceof Error ? err.message : "重试任务创建失败");
    } finally {
      setBusy(false);
    }
  }

  async function markItems(action: "ignore" | "resolve") {
    if (!selectedJob || !selectedItemIds.length) return;
    setBusy(true);
    try {
      if (action === "ignore") {
        await jobsApi.ignoreJobItems(selectedJob.job_id, selectedItemIds);
      } else {
        await jobsApi.resolveJobItems(selectedJob.job_id, selectedItemIds);
      }
      await loadJobDetails(selectedJob.job_id);
      await refresh(selectedJob.job_id);
    } catch (err) {
      onError(err instanceof Error ? err.message : action === "ignore" ? "忽略失败项失败" : "标记解决失败");
    } finally {
      setBusy(false);
    }
  }

  function toggleItem(itemId: string, checked: boolean) {
    setSelectedItemIds((current) => (checked ? Array.from(new Set([...current, itemId])) : current.filter((value) => value !== itemId)));
  }

  function exportReport() {
    if (!selectedJob) return;
    const payload = { job: selectedJob, summary, items };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `job-failure-report-${selectedJob.job_id}.json`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section className="failure-workbench">
      <div className="failure-toolbar">
        <div>
          <strong>失败工作台</strong>
          <span>{failedJobs.length ? `${failedJobs.length} 个任务需要处理` : "当前没有失败任务"}</span>
        </div>
        <button type="button" onClick={() => void refresh()} disabled={busy}>
          <RefreshCw size={15} />
          刷新
        </button>
      </div>

      <div className="failure-layout">
        <aside className="failure-job-list">
          {failedJobs.map((job) => (
            <button
              type="button"
              className={selectedJob?.job_id === job.job_id ? "failure-job-row active" : "failure-job-row"}
              key={job.job_id}
              onClick={() => void selectJob(job.job_id)}
            >
              <strong>{jobKindLabel(job)}</strong>
              <span>{job.status} · {job.failed_items} failed · {job.phase}</span>
            </button>
          ))}
          {!failedJobs.length && (
            <div className="failure-empty">
              <CheckCircle2 size={28} />
              <span>没有需要处理的失败项</span>
            </div>
          )}
        </aside>

        <main className="failure-detail">
          {selectedJob ? (
            <>
              <div className="failure-detail-head">
                <div>
                  <strong>{jobKindLabel(selectedJob)} · {selectedJob.job_id}</strong>
                  <span>{selectedJob.root_id || "全局任务"} · {selectedJob.phase}</span>
                </div>
                <div className="failure-actions">
                  <button type="button" onClick={() => void retry("retry_all_retryable")} disabled={busy || !summary?.retryable_items}>
                    <RotateCcw size={15} />
                    重试可重试项
                  </button>
                  <button type="button" onClick={() => void retry("retry_selected")} disabled={busy || selectedActionableIds.length === 0}>
                    <RotateCcw size={15} />
                    重试选中
                  </button>
                  <button type="button" onClick={() => void markItems("resolve")} disabled={busy || selectedItemIds.length === 0}>
                    <CheckCircle2 size={15} />
                    标记解决
                  </button>
                  <button type="button" onClick={() => void markItems("ignore")} disabled={busy || selectedItemIds.length === 0}>
                    <Ban size={15} />
                    忽略
                  </button>
                  <button type="button" onClick={exportReport} disabled={busy || !items.length}>
                    <Download size={15} />
                    报告
                  </button>
                </div>
              </div>

              <div className="failure-buckets">
                {(summary?.buckets || []).map((bucket) => (
                  <div className="failure-bucket" key={`${bucket.bucket}:${bucket.status}:${bucket.retryable}`}>
                    <AlertTriangle size={15} />
                    <strong>{bucket.bucket}</strong>
                    <span>{bucket.count}</span>
                    <small>{bucket.retryable ? "可重试" : bucket.requires_user_action ? "需人工处理" : "不可自动重试"}</small>
                  </div>
                ))}
              </div>

              <div className="failure-item-table">
                <div className="failure-item-head">
                  <span />
                  <span>状态</span>
                  <span>对象</span>
                  <span>分类</span>
                  <span>错误</span>
                </div>
                {items.map((item) => (
                  <label className="failure-item-row" key={item.item_id}>
                    <input
                      type="checkbox"
                      checked={selectedItemIds.includes(item.item_id)}
                      disabled={busy}
                      onChange={(event) => toggleItem(item.item_id, event.target.checked)}
                    />
                    <span>{item.status}</span>
                    <span title={item.relative_path || item.asset_id || item.item_id}>{item.relative_path || item.asset_id || item.item_id}</span>
                    <span>{item.failure_category || item.error_code || "unknown"}</span>
                    <span title={item.error_message || ""}>{item.error_message || ""}</span>
                  </label>
                ))}
                {!items.length && <div className="failure-empty inline">这个任务没有失败明细</div>}
              </div>
            </>
          ) : (
            <div className="failure-empty large">
              <CheckCircle2 size={34} />
              <span>暂无失败闭环待处理</span>
            </div>
          )}
        </main>
      </div>
    </section>
  );
}

function jobKindLabel(job: CanonicalJob) {
  const labels: Record<string, string> = {
    copy_verify: "拷贝校验",
    scan: "扫描",
    metadata: "元数据",
    thumbnail: "缩略图",
    embedding: "向量",
    video: "视频",
    image_cluster: "相似聚类",
  };
  return labels[job.job_kind] || job.job_kind;
}

async function loadFailureJobs(rootId: string) {
  const pages = await Promise.all(
    FAILURE_JOB_STATUSES.map((status) => jobsApi.listJobs({ limit: 500, status, root_id: rootId || undefined })),
  );
  const jobsById = new Map(pages.flat().map((job) => [job.job_id, job]));
  return Array.from(jobsById.values()).sort((left, right) => String(right.created_at || "").localeCompare(String(left.created_at || "")));
}
