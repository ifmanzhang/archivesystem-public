import { useState } from "react";
import type { VideoShotSettings } from "../components/VideoImportControls";
import { useProcessingActions } from "../hooks/useProcessingActions";
import type { Asset } from "../types";

type DirectoryTarget = {
  root_id: string;
  folder_path?: string;
};

type DirectoryProcessingControllerOptions = {
  visibleAssets: Asset[];
  videoShotSettings: VideoShotSettings;
  selectedDirectoryTargets: DirectoryTarget[];
  triggerJobRefresh: () => void;
  refreshJobsOnly: () => Promise<void>;
  setThumbnailReloadToken: (value: number) => void;
  setError: (value: string) => void;
};

export function useDirectoryProcessingController({
  visibleAssets,
  videoShotSettings,
  selectedDirectoryTargets,
  triggerJobRefresh,
  refreshJobsOnly,
  setThumbnailReloadToken,
  setError,
}: DirectoryProcessingControllerOptions) {
  const [directoryActionInFlight, setDirectoryActionInFlight] = useState(false);
  const {
    backfillMetadata: backfillMetadataForFolder,
    backfillThumbnails: backfillThumbnailsForFolder,
    backfillEmbeddings: backfillEmbeddingsForFolder,
    processVideos: processVideosForFolder,
    processVideoStage: processVideoStageForFolder,
  } = useProcessingActions({
    visibleAssets,
    videoShotSettings,
    triggerJobRefresh,
    refreshJobsOnly,
    setThumbnailReloadToken,
    setError,
  });

  async function runForSelectedFolders(action: (rootId: string, folderPath?: string, options?: { refresh?: boolean }) => Promise<void>) {
    if (directoryActionInFlight) return;
    const targets = selectedDirectoryTargets;
    if (!targets.length) return;
    const isBatch = targets.length > 1;
    setDirectoryActionInFlight(true);
    try {
      for (const target of targets) {
        await action(target.root_id, target.folder_path, { refresh: !isBatch });
        if (isBatch) await new Promise((resolve) => window.setTimeout(resolve, 150));
      }
      if (isBatch) {
        triggerJobRefresh();
        await refreshJobsOnly();
        setThumbnailReloadToken(Date.now());
      }
    } finally {
      setDirectoryActionInFlight(false);
    }
  }

  async function backfillThumbnails(rootId: string, folderPath = "") {
    await runForSelectedFolders((targetRootId, targetFolderPath, options) =>
      backfillThumbnailsForFolder(targetRootId, targetFolderPath ?? "", options),
    );
    if (!selectedDirectoryTargets.length) await backfillThumbnailsForFolder(rootId, folderPath);
  }

  async function backfillMetadata(rootId: string, folderPath = "") {
    await runForSelectedFolders((targetRootId, targetFolderPath, options) =>
      backfillMetadataForFolder(targetRootId, targetFolderPath ?? "", options),
    );
    if (!selectedDirectoryTargets.length) await backfillMetadataForFolder(rootId, folderPath);
  }

  async function backfillEmbeddings(rootId: string, folderPath = "") {
    await runForSelectedFolders((targetRootId, targetFolderPath, options) =>
      backfillEmbeddingsForFolder(targetRootId, targetFolderPath ?? "", options),
    );
    if (!selectedDirectoryTargets.length) await backfillEmbeddingsForFolder(rootId, folderPath);
  }

  async function processVideos(rootId: string, folderPath = "") {
    await runForSelectedFolders((targetRootId, targetFolderPath, options) =>
      processVideosForFolder(targetRootId, targetFolderPath ?? "", options),
    );
    if (!selectedDirectoryTargets.length) await processVideosForFolder(rootId, folderPath);
  }

  async function processVideoStage(stage: Parameters<typeof processVideoStageForFolder>[0], rootId: string, folderPath = "") {
    await runForSelectedFolders((targetRootId, targetFolderPath, options) =>
      processVideoStageForFolder(stage, targetRootId, targetFolderPath ?? "", options),
    );
    if (!selectedDirectoryTargets.length) await processVideoStageForFolder(stage, rootId, folderPath);
  }

  return {
    directoryActionInFlight,
    backfillMetadata,
    backfillThumbnails,
    backfillEmbeddings,
    processVideos,
    processVideoStage,
  };
}
