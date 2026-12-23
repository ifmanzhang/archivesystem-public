import { useEffect, useMemo, useState } from "react";
import { videoApi } from "../../api";
import { runtime, type NativePlayerStatus } from "../../runtime";
import type { Asset, VideoLutStatus } from "../../types";

export type VideoLutOption = NonNullable<VideoLutStatus["luts"]>[number];

type VideoLutSelectionDeps = {
  asset: Asset;
  nativeStatus: NativePlayerStatus | null;
  setNativeError: (message: string) => void;
  setNativeStatusFromAction: (action: Promise<NativePlayerStatus | null>) => Promise<void>;
  setLutPreview: (enabled: boolean) => void;
  reloadPlayer: () => void;
};

export function useVideoLutSelection({
  asset,
  nativeStatus,
  setNativeError,
  setNativeStatusFromAction,
  setLutPreview,
  reloadPlayer,
}: VideoLutSelectionDeps) {
  const [videoLutStatus, setVideoLutStatus] = useState<VideoLutStatus | null>(null);
  const [selectedLutFile, setSelectedLutFile] = useState(asset.metadata?.manual_lut_file || "");
  const [lutSaveStatus, setLutSaveStatus] = useState("");

  useEffect(() => {
    let cancelled = false;
    setSelectedLutFile(asset.metadata?.manual_lut_file || "");
    setLutSaveStatus("");
    videoApi.videoLutStatus()
      .then((result) => {
        if (!cancelled) setVideoLutStatus(result);
      })
      .catch(() => {
        if (!cancelled) setVideoLutStatus(null);
      });
    return () => {
      cancelled = true;
    };
  }, [asset.asset_id, asset.metadata?.manual_lut_file]);

  const sortedVideoLuts = useMemo(
    () =>
      [...(videoLutStatus?.luts || [])].sort((left, right) =>
        `${left.vendor || ""} ${left.name || ""} ${left.file}`.localeCompare(`${right.vendor || ""} ${right.name || ""} ${right.file}`, "zh-Hans"),
      ),
    [videoLutStatus],
  );
  const autoLutLabel = nativeStatus?.lut_name ? `自动匹配 LUT (${nativeStatus.lut_name})` : "自动匹配 LUT";

  async function saveLoupeLut() {
    setLutSaveStatus("保存中...");
    try {
      const persistedLut = selectedLutFile === "__none__" ? null : selectedLutFile || null;
      await videoApi.setVideoLut(asset.asset_id, persistedLut);
      setLutSaveStatus(persistedLut ? "已指定 LUT，正在重载播放链路" : "已恢复自动匹配，正在重载播放链路");
      if (runtime.isDesktop()) {
        reloadPlayer();
      }
    } catch (err) {
      setLutSaveStatus(err instanceof Error ? err.message : "保存 LUT 选择失败");
    }
  }

  async function applyLoupeLutChoice(value: string) {
    setSelectedLutFile(value);
    setLutSaveStatus("");
    if (value === "__none__") {
      setLutPreview(false);
      if (runtime.isDesktop()) {
        await setNativeStatusFromAction(runtime.nativePlayerSetLut(false));
      }
      return;
    }
    setLutPreview(true);
    try {
      await videoApi.setVideoLut(asset.asset_id, value || null);
      if (runtime.isDesktop()) {
        reloadPlayer();
      }
    } catch (err) {
      setNativeError(err instanceof Error ? err.message : "LUT selection failed");
    }
  }

  return {
    videoLutStatus,
    selectedLutFile,
    setSelectedLutFile,
    lutSaveStatus,
    sortedVideoLuts,
    autoLutLabel,
    saveLoupeLut,
    applyLoupeLutChoice,
  };
}
