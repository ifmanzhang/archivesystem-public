import { useEffect, useRef, useState } from "react";

import { assetsApi, mediaUrlsApi } from "../api";
import type {
  AdjustedPreviewResult,
  AdjustmentBatchResult,
  AdjustmentBaseline,
  AdjustmentCurvePoint,
  AdjustmentCurves,
  AdjustmentPreset,
  Asset,
  ImageAdjustments,
  RgbHistogram,
} from "../types";
import type { ZoomMode } from "../WebGLImageCanvas";
import {
  defaultAdjustmentBaseline,
  defaultImageAdjustments,
  identityCurve,
  normalizeBaseline,
  normalizeClientAdjustments,
  normalizeCurve,
} from "./imageLoupeAdjustmentModel";

const RAW_PREVIEW_FORMATS = new Set(["arw", "srf", "sr2", "dng", "cr2", "cr3", "nef", "raf", "orf", "rw2", "rwl", "pef", "srw"]);

export type CurveChannel = keyof AdjustmentCurves;

export type ImageLoupeController = {
  active: boolean;
  originalPreviewSrc: string;
  previewSrc: string;
  status: string;
  zoomMode: ZoomMode;
  setZoomMode: (mode: ZoomMode) => void;
  beforeAfter: boolean;
  setBeforeAfter: (enabled: boolean) => void;
  fitKey: string;
  adjustments: ImageAdjustments;
  baseline: AdjustmentBaseline;
  histogram: RgbHistogram | null;
  histogramStatus: string;
  presets: AdjustmentPreset[];
  presetsLoading: boolean;
  presetStatus: string;
  ready: boolean;
  activeCurve: CurveChannel;
  setActiveCurve: (channel: CurveChannel) => void;
  updateAdjustment: (key: keyof Omit<ImageAdjustments, "curves">, value: number) => void;
  updateCurve: (channel: CurveChannel, points: AdjustmentCurvePoint[]) => void;
  resetAdjustmentGroup: (values: Partial<Omit<ImageAdjustments, "curves">>) => void;
  resetWhiteBalance: () => void;
  resetBasicAdjustments: () => void;
  resetAllCurves: () => void;
  resetAllAdjustments: () => void;
  refreshPresets: () => Promise<void>;
  savePreset: (name: string) => Promise<void>;
  applyPreset: (preset: AdjustmentPreset) => void;
  deletePreset: (presetId: string) => Promise<void>;
  copyAdjustmentsTo: (targetAssetIds: string[]) => Promise<AdjustmentBatchResult>;
  onCanvasStatus: (status: string) => void;
};

export function useImageLoupeAdjustments(asset: Asset | null, active: boolean): ImageLoupeController {
  const requestIdRef = useRef(0);
  const renderJsonRef = useRef("");
  const skipRenderRef = useRef(true);
  const adjustedPreviewReadyRef = useRef(false);
  const defaultBaseline = defaultAdjustmentBaseline();
  const [baseline, setBaseline] = useState<AdjustmentBaseline>(defaultBaseline);
  const [originalPreviewSrc, setOriginalPreviewSrc] = useState("");
  const [previewSrc, setPreviewSrc] = useState("");
  const [status, setStatus] = useState("正在加载预览...");
  const [zoomMode, setZoomMode] = useState<ZoomMode>("fit");
  const [beforeAfter, setBeforeAfter] = useState(false);
  const [adjustments, setAdjustments] = useState<ImageAdjustments>(defaultImageAdjustments(defaultBaseline));
  const [histogram, setHistogram] = useState<RgbHistogram | null>(null);
  const [histogramStatus, setHistogramStatus] = useState("等待调整后预览");
  const [presets, setPresets] = useState<AdjustmentPreset[]>([]);
  const [presetsLoading, setPresetsLoading] = useState(false);
  const [presetStatus, setPresetStatus] = useState("");
  const [ready, setReady] = useState(false);
  const [activeCurve, setActiveCurve] = useState<CurveChannel>("luma");
  const [fitKey, setFitKey] = useState("idle");
  const assetId = asset?.asset_id || "";
  const isRaw = Boolean(asset?.is_raw) || RAW_PREVIEW_FORMATS.has((asset?.file_format || "").toLowerCase());

  useEffect(() => {
    if (!active || !asset || asset.media_type !== "image") {
      requestIdRef.current += 1;
      setOriginalPreviewSrc("");
      setPreviewSrc("");
      setHistogram(null);
      setHistogramStatus("等待调整后预览");
      setReady(false);
      return;
    }

    const requestId = requestIdRef.current + 1;
    requestIdRef.current = requestId;
    renderJsonRef.current = "";
    skipRenderRef.current = true;
    adjustedPreviewReadyRef.current = false;
    setReady(false);
    setBaseline(defaultBaseline);
    setAdjustments(defaultImageAdjustments(defaultBaseline));
    setHistogram(null);
    setHistogramStatus("正在生成调整后直方图...");
    setZoomMode("fit");
    setBeforeAfter(false);
    setFitKey(`${asset.asset_id}:initial`);
    const initialPreviewSrc = `${mediaUrlsApi.previewUrl(asset.asset_id)}?v=${requestId}-${Date.now()}-initial`;
    setOriginalPreviewSrc(initialPreviewSrc);
    setPreviewSrc(initialPreviewSrc);
    setStatus(isRaw ? "正在加载相机预览，后台生成 RAW 匹配预览..." : "正在生成全分辨率预览...");

    assetsApi
      .fullPreview(asset.asset_id, isRaw ? "raw_full_decode" : "best")
      .then((result) => {
        if (requestId !== requestIdRef.current) return;
        if (result.status === "ready") {
          const method =
            result.generation_method === "raw_matched_preview"
              ? "RAW 匹配预览"
              : result.generation_method === "raw_full_decode"
                ? "RAW 中性解码"
                : "全分辨率预览";
          const fullPreviewSrc = `${mediaUrlsApi.previewUrl(asset.asset_id)}?v=${requestId}-${Date.now()}-full`;
          setOriginalPreviewSrc(fullPreviewSrc);
          if (!adjustedPreviewReadyRef.current) {
            setStatus(result.cached ? `已加载 ${method} 缓存` : `已生成 ${method}`);
            setPreviewSrc(fullPreviewSrc);
            setFitKey(`${asset.asset_id}:full:${Date.now()}`);
          }
        } else {
          if (!adjustedPreviewReadyRef.current) setStatus(result.error || "全分辨率预览生成失败，使用当前预览");
        }
      })
      .catch((err) => {
        if (requestId !== requestIdRef.current) return;
        if (!adjustedPreviewReadyRef.current) setStatus(err instanceof Error ? err.message : "全分辨率预览生成失败");
      });

    assetsApi
      .adjustments(asset.asset_id)
      .then((record) => {
        if (requestId !== requestIdRef.current) return undefined;
        const nextBaseline = normalizeBaseline(record.baseline);
        const next = normalizeClientAdjustments(record.adjustments, nextBaseline);
        setBaseline(nextBaseline);
        setAdjustments(next);
        setReady(true);
        renderJsonRef.current = JSON.stringify(next);
        skipRenderRef.current = true;
        setStatus(record.is_default ? "正在生成默认调整直方图..." : "正在应用已保存的调整...");
        return assetsApi.renderAdjustedPreview(asset.asset_id, next, { save: false }).then((result) => {
          if (requestId !== requestIdRef.current) return;
          applyAdjustedPreviewResult(result, requestId, asset.asset_id, record.is_default ? (isRaw ? "已生成 RAW 默认调整直方图" : "已生成默认调整直方图") : "已应用保存的调整");
        });
      })
      .catch((err) => {
        if (requestId !== requestIdRef.current) return;
        setReady(true);
        setStatus(err instanceof Error ? err.message : "调整参数读取失败");
        setHistogramStatus(err instanceof Error ? err.message : "直方图不可用");
      });

    return () => {
      requestIdRef.current += 1;
    };
  }, [active, assetId, asset?.segment_id, asset?.file_format, asset?.is_raw, asset?.media_type, isRaw]);

  useEffect(() => {
    if (!active || !asset || asset.media_type !== "image") return;
    let cancelled = false;
    setPresetsLoading(true);
    assetsApi
      .adjustmentPresets()
      .then((items) => {
        if (!cancelled) setPresets(items);
      })
      .catch((err) => {
        if (!cancelled) setPresetStatus(err instanceof Error ? err.message : "调整预设读取失败");
      })
      .finally(() => {
        if (!cancelled) setPresetsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [active, asset?.asset_id, asset?.media_type]);

  useEffect(() => {
    if (!active || !asset || !ready) return;
    const json = JSON.stringify(adjustments);
    if (skipRenderRef.current) {
      skipRenderRef.current = false;
      return;
    }
    if (json === renderJsonRef.current) return;
    const requestId = requestIdRef.current;
    const timeout = window.setTimeout(() => {
      setStatus("正在用 16bit 线性管线重算调整预览...");
      setHistogramStatus("正在生成调整后直方图...");
      assetsApi
        .renderAdjustedPreview(asset.asset_id, adjustments)
        .then((result) => {
          if (requestId !== requestIdRef.current) return;
          if (result.status === "ready") {
            renderJsonRef.current = json;
            applyAdjustedPreviewResult(result, requestId, asset.asset_id, "已应用调整");
          } else {
            setStatus(result.error || "调整预览生成失败");
            setHistogramStatus(result.error || "直方图不可用");
          }
        })
        .catch((err) => {
          if (requestId !== requestIdRef.current) return;
          setStatus(err instanceof Error ? err.message : "调整预览生成失败");
          setHistogramStatus(err instanceof Error ? err.message : "直方图不可用");
        });
    }, 550);
    return () => window.clearTimeout(timeout);
  }, [active, adjustments, ready, asset]);

  function applyAdjustedPreviewResult(result: AdjustedPreviewResult, requestId: number, currentAssetId: string, readyStatus: string) {
    if (result.status === "ready") {
      adjustedPreviewReadyRef.current = true;
      setPreviewSrc(`${mediaUrlsApi.adjustedPreviewUrl(currentAssetId)}?v=${requestId}-${Date.now()}-adjusted`);
      setFitKey(`${currentAssetId}:adjusted:${Date.now()}`);
      setStatus(readyStatus);
      setHistogram(result.histogram || null);
      setHistogramStatus(result.histogram ? "显示最终调整输出" : "直方图不可用");
    } else {
      setStatus(result.error || "调整预览生成失败");
      setHistogramStatus(result.error || "直方图不可用");
    }
  }

  function updateAdjustment(key: keyof Omit<ImageAdjustments, "curves">, value: number) {
    setAdjustments((current) => ({ ...current, [key]: value }));
  }

  function updateCurve(channel: CurveChannel, points: AdjustmentCurvePoint[]) {
    setAdjustments((current) => ({
      ...current,
      curves: {
        ...current.curves,
        [channel]: normalizeCurve(points),
      },
    }));
  }

  function resetAllAdjustments() {
    if (!asset) return;
    const requestId = requestIdRef.current;
    setStatus("正在重置调整...");
    setHistogramStatus("正在生成调整后直方图...");
    assetsApi
      .resetAdjustments(asset.asset_id)
      .then((record) => {
        if (requestId !== requestIdRef.current) return;
        const nextBaseline = normalizeBaseline(record.baseline);
        const next = normalizeClientAdjustments(record.adjustments, nextBaseline);
        renderJsonRef.current = JSON.stringify(next);
        skipRenderRef.current = true;
        setBaseline(nextBaseline);
        setAdjustments(next);
        setHistogram(null);
        return assetsApi.renderAdjustedPreview(asset.asset_id, next, { save: false }).then((result) => {
          if (requestId !== requestIdRef.current) return;
          applyAdjustedPreviewResult(result, requestId, asset.asset_id, "已重置调整");
        });
      })
      .catch((err) => {
        if (requestId !== requestIdRef.current) return;
        setStatus(err instanceof Error ? err.message : "重置调整失败");
        setHistogramStatus(err instanceof Error ? err.message : "直方图不可用");
      });
  }

  function resetAdjustmentGroup(values: Partial<Omit<ImageAdjustments, "curves">>) {
    setAdjustments((current) => ({ ...current, ...values }));
  }

  function resetWhiteBalance() {
    resetAdjustmentGroup({ temperature_kelvin: baseline.temperature_kelvin, tint: baseline.tint });
  }

  function resetBasicAdjustments() {
    resetAdjustmentGroup({ exposure_ev: 0, contrast: 0, saturation: 0 });
  }

  function resetAllCurves() {
    setAdjustments((current) => ({
      ...current,
      curves: {
        luma: identityCurve(),
        r: identityCurve(),
        g: identityCurve(),
        b: identityCurve(),
      },
    }));
  }

  function onCanvasStatus(nextStatus: string) {
    if (shouldPromoteCanvasStatus(nextStatus)) {
      setStatus(nextStatus);
    }
  }

  async function refreshPresets() {
    setPresetsLoading(true);
    try {
      const items = await assetsApi.adjustmentPresets();
      setPresets(items);
    } finally {
      setPresetsLoading(false);
    }
  }

  async function savePreset(name: string) {
    const preset = await assetsApi.createAdjustmentPreset({ name, adjustments });
    setPresets((current) => [preset, ...current.filter((item) => item.preset_id !== preset.preset_id)]);
    setPresetStatus(`已保存预设：${preset.name}`);
  }

  function applyPreset(preset: AdjustmentPreset) {
    const next = normalizeClientAdjustments(preset.adjustments, baseline);
    setAdjustments(next);
    setPresetStatus(`已应用预设：${preset.name}`);
  }

  async function deletePreset(presetId: string) {
    const deleted = await assetsApi.deleteAdjustmentPreset(presetId);
    setPresets((current) => current.filter((item) => item.preset_id !== presetId));
    setPresetStatus(`已删除预设：${deleted.name}`);
  }

  async function copyAdjustmentsTo(targetAssetIds: string[]) {
    if (!asset || targetAssetIds.length === 0) {
      return { source_asset_id: asset?.asset_id || null, source_version: null, copied: 0, skipped: 0, results: [] };
    }
    const result = await assetsApi.applyAdjustmentsToAssets(asset.asset_id, targetAssetIds);
    setPresetStatus(`已复制 ${result.copied || 0} 张，跳过 ${result.skipped || 0} 张`);
    return result;
  }

  return {
    active,
    originalPreviewSrc,
    previewSrc,
    status,
    zoomMode,
    setZoomMode,
    beforeAfter,
    setBeforeAfter,
    fitKey,
    adjustments,
    baseline,
    histogram,
    histogramStatus,
    presets,
    presetsLoading,
    presetStatus,
    ready,
    activeCurve,
    setActiveCurve,
    updateAdjustment,
    updateCurve,
    resetAdjustmentGroup,
    resetWhiteBalance,
    resetBasicAdjustments,
    resetAllCurves,
    resetAllAdjustments,
    refreshPresets,
    savePreset,
    applyPreset,
    deletePreset,
    copyAdjustmentsTo,
    onCanvasStatus,
  };
}

export { defaultAdjustmentBaseline, defaultImageAdjustments, identityCurve, normalizeClientAdjustments, normalizeCurve };

function shouldPromoteCanvasStatus(status: string) {
  return status.includes("不可用") || status.includes("初始化失败") || status.includes("context lost") || status.includes("texture");
}
