import { CopyCheck, Pause, Play, RefreshCw, Square } from "lucide-react";
import type { CopyJob } from "../types";
import { copyStatusLabel, formatBytes } from "../utils/formatting";

export function CopyVerifyWorkspace({
  algorithm,
  setAlgorithm,
  sourcePath,
  sourcePaths,
  destinationPath,
  destinationPaths,
  copyJobs,
  selectedJobId,
  selectedJob,
  busy,
  onCreateJob,
  onRefresh,
  onSelectJob,
  onClearSelection,
  onControlJob,
}: {
  algorithm: string;
  setAlgorithm: (value: string) => void;
  sourcePath: string;
  sourcePaths?: string[];
  destinationPath: string;
  destinationPaths?: string[];
  copyJobs: CopyJob[];
  selectedJobId: string;
  selectedJob: CopyJob | null;
  busy: boolean;
  onCreateJob: () => void;
  onRefresh: () => void;
  onSelectJob: (jobId: string) => void;
  onClearSelection: () => void;
  onControlJob: (action: "pause" | "resume" | "cancel") => void;
}) {
  const progress = selectedJob && selectedJob.total_files > 0 ? Math.round((selectedJob.processed_files / selectedJob.total_files) * 100) : 0;
  const items = selectedJob?.items?.slice(0, 300) || [];
  const copyProgress = selectedJob && selectedJob.total_bytes > 0 ? Math.round((selectedJob.copied_bytes / selectedJob.total_bytes) * 100) : progress;
  const verifyProgress = selectedJob && selectedJob.total_files > 0 ? Math.round((selectedJob.verified_files / selectedJob.total_files) * 100) : 0;
  const hasSources = (sourcePaths?.length || 0) > 0 || !!sourcePath.trim();
  const hasDestinations = (destinationPaths?.length || 0) > 0 || !!destinationPath.trim();
  const hasCopyErrors = !!selectedJob && (selectedJob.conflict_files > 0 || selectedJob.failed_files > 0 || selectedJob.critical_failures > 0);
  return (
    <section className="copy-workspace">
      <header className="copy-header">
        <label className="copy-algorithm-control">
          <span>校验算法</span>
          <select value={algorithm} onChange={(event) => setAlgorithm(event.target.value)}>
            <option value="xxhash64">xxHash64</option>
            <option value="md5">MD5</option>
            <option value="sha1">SHA-1</option>
            <option value="blake3">BLAKE3</option>
          </select>
        </label>
        <div className="copy-actions">
          <button onClick={onRefresh}>
            <RefreshCw size={16} />
            刷新
          </button>
          <button className="primary" onClick={onCreateJob} disabled={busy || !hasSources || !hasDestinations}>
            <CopyCheck size={16} />
            创建并开始
          </button>
        </div>
      </header>

      <section
        className="copy-job-detail copy-job-detail-full"
        onClick={(event) => {
          if (event.currentTarget === event.target) onClearSelection();
        }}
      >
        <div className="copy-job-list-inline">
          {copyJobs.map((job) => (
            <button key={job.job_id} className={selectedJobId === job.job_id ? "copy-job-button active" : "copy-job-button"} onClick={() => onSelectJob(job.job_id)}>
              <strong>
                {job.source_root_label} → {job.destination_root_label}
              </strong>
              <span>
                {job.status} · {job.verified_files}/{job.total_files} · {formatBytes(job.total_bytes)}
              </span>
            </button>
          ))}
          {!copyJobs.length && <p className="empty-copy">暂无拷贝校验任务</p>}
        </div>
        {selectedJob ? (
          <>
            <div className={hasCopyErrors ? "copy-progress-card has-copy-errors" : "copy-progress-card"}>
              <div>
                <strong>
                  {selectedJob.source_root_label} → {selectedJob.destination_root_label}
                </strong>
                <span>
                  {selectedJob.algorithm} · {selectedJob.status} · {selectedJob.processed_files}/{selectedJob.total_files} · {formatBytes(selectedJob.total_bytes)}
                </span>
              </div>
              <div className="copy-progress-pair">
                <label>
                  <span>拷贝 {copyProgress}%</span>
                  <div className="copy-progress-bar copy-progress-copy">
                    <span style={{ width: `${copyProgress}%` }} />
                  </div>
                </label>
                <label>
                  <span>校验 {verifyProgress}%</span>
                  <div className="copy-progress-bar copy-progress-verify">
                    <span style={{ width: `${verifyProgress}%` }} />
                  </div>
                </label>
              </div>
              <div className="copy-stats">
                <span>源 {selectedJob.source_root_label}</span>
                <span>目标 {selectedJob.destination_root_label}</span>
                <span>已校验 {selectedJob.verified_files}</span>
                <span>冲突 {selectedJob.conflict_files}</span>
                <span>失败 {selectedJob.failed_files}</span>
                <span>严重 {selectedJob.critical_failures}</span>
                <span>剩余 {selectedJob.total_files - selectedJob.processed_files} 个文件</span>
              </div>
              <div className="copy-actions">
                <button onClick={() => onControlJob("pause")} disabled={selectedJob.status !== "running"}>
                  <Pause size={16} />
                  暂停
                </button>
                <button onClick={() => onControlJob("resume")} disabled={!["pausing", "paused"].includes(selectedJob.status)}>
                  <Play size={16} />
                  继续
                </button>
                <button className="danger" onClick={() => onControlJob("cancel")} disabled={!["created", "running", "pausing", "paused"].includes(selectedJob.status)}>
                  <Square size={16} />
                  取消
                </button>
              </div>
            </div>

            <div className="copy-items-table">
              <div className="copy-items-head">
                <span>文件</span>
                <span>状态</span>
                <span>大小</span>
                <span>错误</span>
              </div>
              {items.map((item) => (
                <div className={item.status === "hash_mismatch" ? "copy-item-row critical" : "copy-item-row"} key={item.item_id}>
                  <span title={item.relative_path}>{item.file_name}</span>
                  <span>{copyStatusLabel(item.status)}</span>
                  <span>{formatBytes(item.size_bytes)}</span>
                  <span>{item.error_message || ""}</span>
                </div>
              ))}
            </div>
          </>
        ) : (
          <div className="empty-state">
            <CopyCheck size={34} />
            <span>选择或创建一个拷贝校验任务</span>
          </div>
        )}
      </section>
    </section>
  );
}
