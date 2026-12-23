from __future__ import annotations

from dataclasses import dataclass


DEFAULT_STALE_MINUTES = 30
IMAGE_CLUSTER_JOB_TYPE = "image_cluster"
IMAGE_CLUSTER_STALE_MINUTES = 10
IMAGE_CLUSTER_STALE_ERROR = "聚类任务长时间没有进度更新，可能是服务重启或后台线程中断；已标记为失败，请重新分析。"


@dataclass(frozen=True)
class StaleJobPolicy:
    stale_minutes: int
    error_message: str | None = None


def stale_job_policy(job_type: str) -> StaleJobPolicy:
    if job_type == IMAGE_CLUSTER_JOB_TYPE:
        return StaleJobPolicy(
            stale_minutes=IMAGE_CLUSTER_STALE_MINUTES,
            error_message=IMAGE_CLUSTER_STALE_ERROR,
        )
    return StaleJobPolicy(stale_minutes=DEFAULT_STALE_MINUTES)
