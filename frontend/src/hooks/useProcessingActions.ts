import { videoApi } from "../api/video";
import { jobsApi } from "../features/jobs/api";
import type { Asset } from "../types";
import type { VideoShotSettings, VideoStageName } from "../components/VideoImportControls";

type ProcessingActionOptions = {
  refresh?: boolean;
};

function assetInFolder(asset: Asset, rootId: string, folderPath: string) {
  if (asset.root_id !== rootId) return false;
  if (!folderPath) return true;
  return asset.relative_path === folderPath || asset.relative_path.startsWith(`${folderPath}/`) || asset.relative_path.startsWith(`${folderPath}\\`);
}

export function useProcessingActions({
  visibleAssets,
  videoShotSettings,
  triggerJobRefresh,
  refreshJobsOnly,
  setThumbnailReloadToken,
  setError,
}: {
  visibleAssets: Asset[];
  videoShotSettings: VideoShotSettings;
  triggerJobRefresh: () => void;
  refreshJobsOnly: () => Promise<void>;
  setThumbnailReloadToken: (value: number) => void;
  setError: (value: string) => void;
}) {
  async function backfillMetadata(rootId: string, folderPath = "", options: ProcessingActionOptions = {}) {
    try {
      await jobsApi.backfillMetadata(rootId, folderPath);
      if (options.refresh !== false) {
        triggerJobRefresh();
        await refreshJobsOnly();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "读取元数据失败");
    }
  }

  async function backfillThumbnails(rootId: string, folderPath = "", options: ProcessingActionOptions = {}) {
    try {
      const priorityIds = visibleAssets
        .filter((asset) => assetInFolder(asset, rootId, folderPath) && asset.media_type === "image")
        .slice(0, 120)
        .map((asset) => asset.asset_id);
      await jobsApi.backfillThumbnails(rootId, false, folderPath, priorityIds);
      if (options.refresh !== false) {
        triggerJobRefresh();
        await refreshJobsOnly();
        setThumbnailReloadToken(Date.now());
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "生成缩略图失败");
    }
  }

  async function backfillEmbeddings(rootId: string, folderPath = "", options: ProcessingActionOptions = {}) {
    try {
      const priorityIds = visibleAssets
        .filter((asset) => assetInFolder(asset, rootId, folderPath) && asset.media_type === "image")
        .slice(0, 120)
        .map((asset) => asset.asset_id);
      await jobsApi.backfillEmbeddings(rootId, folderPath, priorityIds);
      if (options.refresh !== false) {
        triggerJobRefresh();
        await refreshJobsOnly();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "生成 embedding 失败");
    }
  }

  async function processVideos(rootId: string, folderPath = "", options: ProcessingActionOptions = {}) {
    try {
      await videoApi.processVideos({ root_id: rootId, folder_path: folderPath || null, ...videoShotSettings });
      if (options.refresh !== false) {
        triggerJobRefresh();
        await refreshJobsOnly();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "视频代理和镜头索引生成失败");
    }
  }

  async function processVideoStage(stage: VideoStageName, rootId: string, folderPath = "", options: ProcessingActionOptions = {}) {
    try {
      await videoApi.processVideoStage(stage, { root_id: rootId, folder_path: folderPath || null, ...videoShotSettings });
      if (options.refresh !== false) {
        triggerJobRefresh();
        await refreshJobsOnly();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "视频阶段任务失败");
    }
  }

  return {
    backfillMetadata,
    backfillThumbnails,
    backfillEmbeddings,
    processVideos,
    processVideoStage,
  };
}
