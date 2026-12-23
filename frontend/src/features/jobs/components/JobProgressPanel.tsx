import { useEffect, useState } from "react";
import { CopyCheck, FolderPlus, GitBranch, Image as ImageIcon, Pause, Play, Sparkles, X } from "lucide-react";
import type { CanonicalJob } from "../models";
import { canCancelJob, canPauseJob, canResumeJob, supportsInteractiveJobControl } from "../utils/jobModel";
import { buildJobProgressViewModels, formatJobDuration } from "../utils/jobProgressViewModel";

export type JobProgressPanelProps = {
  jobs: CanonicalJob[];
  onCancel: (jobId: string) => void;
  onPause: (jobId: string) => void;
  onResume: (jobId: string) => void;
};

export function JobProgressPanel({ jobs, onCancel, onPause, onResume }: JobProgressPanelProps) {
  const [nowMs, setNowMs] = useState(() => Date.now());
  useEffect(() => {
    if (!jobs.length) return;
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [jobs.length]);

  if (!jobs.length) return null;
  return (
    <div className="job-progress-panel">
      {buildJobProgressViewModels(jobs, nowMs).map((viewModel) => {
        const job = viewModel.representativeJob;
        const canResume = viewModel.jobs.some(canResumeJob);
        const canPause = viewModel.jobs.some(canPauseJob);
        const canCancel = viewModel.jobs.some(canCancelJob);
        const supportsControl = viewModel.jobs.some(supportsInteractiveJobControl);
        return (
          <div className="job-progress-card" key={viewModel.key}>
            <div className="job-progress-head">
              <strong>
                {jobIcon(job.job_kind)}
                {viewModel.title}
              </strong>
              {supportsControl && (canResume ? (
                <button
                  className="job-cancel-button"
                  title="继续任务"
                  onClick={() => viewModel.jobs.filter(canResumeJob).forEach((item) => onResume(item.job_id))}
                >
                  <Play size={13} />
                </button>
              ) : (
                <button
                  className="job-cancel-button"
                  title={job.status === "pausing" ? "正在暂停" : "暂停任务"}
                  onClick={() => viewModel.jobs.filter(canPauseJob).forEach((item) => onPause(item.job_id))}
                  disabled={!canPause}
                >
                  <Pause size={13} />
                </button>
              ))}
              {supportsControl && <button
                className="job-cancel-button"
                title={job.status === "cancelling" ? "正在取消" : "取消任务"}
                onClick={() => viewModel.jobs.filter(canCancelJob).forEach((item) => onCancel(item.job_id))}
                disabled={!canCancel}
              >
                <X size={13} />
              </button>}
            </div>
            <div className="job-progress-count">
              {viewModel.totalItems > 0
                ? viewModel.indeterminate
                  ? `已处理 ${viewModel.processedItems} / 已发现 ${viewModel.totalItems}`
                  : `${viewModel.processedItems}/${viewModel.totalItems}`
                : "等待开始"}
            </div>
            <div
              className={viewModel.indeterminate ? "job-progress-bar indeterminate" : "job-progress-bar"}
              aria-label={`${viewModel.title}进度 ${viewModel.indeterminate ? "发现中" : `${viewModel.percent}%`}`}
            >
              <span style={{ width: `${viewModel.percent}%` }} />
            </div>
            <div className="job-progress-meta">
              <span>{viewModel.phaseLabel}</span>
              {viewModel.fpsAverage > 0 && <span>{viewModel.fpsAverage.toFixed(1)} fps</span>}
              {viewModel.framesDone > 0 && <span>{viewModel.framesDone} 帧</span>}
              <span>{job.status === "cancelling" ? "正在取消" : viewModel.indeterminate ? "发现中" : `${viewModel.percent}%`}</span>
              {viewModel.etaSeconds !== null && <span>剩余 {formatJobDuration(viewModel.etaSeconds)}</span>}
              {viewModel.failedItems > 0 && <span>失败 {viewModel.failedItems}</span>}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function jobIcon(jobKind: string) {
  if (jobKind === "embedding") return <Sparkles size={15} />;
  if (jobKind === "thumbnail") return <ImageIcon size={15} />;
  if (jobKind === "image_cluster") return <GitBranch size={15} />;
  if (jobKind === "copy_verify") return <CopyCheck size={15} />;
  return <FolderPlus size={15} />;
}
