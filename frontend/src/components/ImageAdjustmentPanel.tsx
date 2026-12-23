import { useEffect, useRef, useState } from "react";
import type { MouseEvent as ReactMouseEvent, PointerEvent as ReactPointerEvent, ReactNode } from "react";
import { Copy, RotateCcw, Save, Trash2 } from "lucide-react";

import type { AdjustmentCurvePoint, RgbHistogram } from "../types";
import type { CurveChannel, ImageLoupeController } from "../hooks/useImageLoupeAdjustments";
import { identityCurve, normalizeCurve } from "../hooks/useImageLoupeAdjustments";

const CURVE_CHANNELS: Array<[CurveChannel, string]> = [
  ["luma", "明度"],
  ["r", "R"],
  ["g", "G"],
  ["b", "B"],
];
const CURVE_SIZE = 160;
const HISTOGRAM_WIDTH = 256;
const HISTOGRAM_HEIGHT = 96;
const HISTOGRAM_LOG_STRENGTH = 80;
const HISTOGRAM_NOISE_FLOOR_RATIO = 0.0008;

export function ImageAdjustmentPanel({
  controller,
  copyTargetCount = 0,
  onCopyToVisible,
}: {
  controller: ImageLoupeController;
  copyTargetCount?: number;
  onCopyToVisible?: () => Promise<void> | void;
}) {
  return (
    <div className="loupe-adjust-panel">
      <HistogramPanel histogram={controller.histogram} status={controller.histogramStatus} />
      <PresetPanel controller={controller} copyTargetCount={copyTargetCount} onCopyToVisible={onCopyToVisible} />
      <div className="adjust-section-header">
        <div>
          <strong>调整</strong>
          <span>白平衡来自 {baselineLabel(controller.baseline.source)}</span>
        </div>
        <button onClick={controller.resetAllAdjustments} title="重置全部">
          <RotateCcw size={14} />
          重置
        </button>
      </div>
      <AdjustmentGroup title="白平衡" onReset={controller.resetWhiteBalance}>
        <AdjustmentSlider
          label="色温"
          value={controller.adjustments.temperature_kelvin}
          min={2000}
          max={50000}
          step={50}
          unit="K"
          onChange={(value) => controller.updateAdjustment("temperature_kelvin", value)}
        />
        <AdjustmentSlider label="色调" value={controller.adjustments.tint} min={-150} max={150} onChange={(value) => controller.updateAdjustment("tint", value)} />
      </AdjustmentGroup>
      <AdjustmentGroup title="基础调整" onReset={controller.resetBasicAdjustments}>
        <AdjustmentSlider label="曝光" value={controller.adjustments.exposure_ev} min={-5} max={5} step={0.05} unit="EV" onChange={(value) => controller.updateAdjustment("exposure_ev", value)} />
        <AdjustmentSlider label="对比度" value={controller.adjustments.contrast} min={-100} max={100} onChange={(value) => controller.updateAdjustment("contrast", value)} />
        <AdjustmentSlider label="饱和度" value={controller.adjustments.saturation} min={-100} max={100} onChange={(value) => controller.updateAdjustment("saturation", value)} />
      </AdjustmentGroup>
      <AdjustmentGroup title="曲线" onReset={controller.resetAllCurves}>
        <div className="curve-editor">
          <div className="curve-tabs" role="tablist" aria-label="曲线通道">
            {CURVE_CHANNELS.map(([channel, label]) => (
              <button key={channel} className={controller.activeCurve === channel ? "active" : ""} onClick={() => controller.setActiveCurve(channel)}>
                {label}
              </button>
            ))}
          </div>
          <CurveEditor
            points={controller.adjustments.curves[controller.activeCurve]}
            onChange={(points) => controller.updateCurve(controller.activeCurve, points)}
          />
        </div>
      </AdjustmentGroup>
    </div>
  );
}

function PresetPanel({
  controller,
  copyTargetCount,
  onCopyToVisible,
}: {
  controller: ImageLoupeController;
  copyTargetCount: number;
  onCopyToVisible?: () => Promise<void> | void;
}) {
  const [selectedPresetId, setSelectedPresetId] = useState("");
  const [busy, setBusy] = useState<"save" | "delete" | "copy" | null>(null);
  const selectedPreset = controller.presets.find((preset) => preset.preset_id === selectedPresetId) || null;

  useEffect(() => {
    if (!selectedPresetId && controller.presets.length) {
      setSelectedPresetId(controller.presets[0].preset_id);
    } else if (selectedPresetId && !controller.presets.some((preset) => preset.preset_id === selectedPresetId)) {
      setSelectedPresetId(controller.presets[0]?.preset_id || "");
    }
  }, [controller.presets, selectedPresetId]);

  async function savePreset() {
    const name = window.prompt("预设名称", selectedPreset?.name || "新调整预设")?.trim();
    if (!name) return;
    setBusy("save");
    try {
      await controller.savePreset(name);
    } finally {
      setBusy(null);
    }
  }

  async function deletePreset() {
    if (!selectedPreset) return;
    setBusy("delete");
    try {
      await controller.deletePreset(selectedPreset.preset_id);
    } finally {
      setBusy(null);
    }
  }

  async function copyToVisible() {
    if (!onCopyToVisible || copyTargetCount === 0) return;
    setBusy("copy");
    try {
      await onCopyToVisible();
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="adjust-preset-panel">
      <div className="adjust-preset-row">
        <label>
          <span>调整预设</span>
          <select
            aria-label="调整预设"
            value={selectedPresetId}
            onChange={(event) => setSelectedPresetId(event.target.value)}
            disabled={controller.presetsLoading || controller.presets.length === 0}
          >
            {controller.presets.length === 0 ? (
              <option value="">暂无预设</option>
            ) : (
              controller.presets.map((preset) => (
                <option key={preset.preset_id} value={preset.preset_id}>
                  {preset.name}
                </option>
              ))
            )}
          </select>
        </label>
      </div>
      <div className="adjust-preset-actions">
        <button onClick={() => selectedPreset && controller.applyPreset(selectedPreset)} disabled={!selectedPreset || Boolean(busy)}>
          应用预设
        </button>
        <button onClick={savePreset} disabled={Boolean(busy)} title="保存当前调整为预设">
          <Save size={13} />
          保存
        </button>
        <button onClick={deletePreset} disabled={!selectedPreset || Boolean(busy)} title="删除选中的预设">
          <Trash2 size={13} />
          删除
        </button>
      </div>
      <button className="adjust-copy-button" onClick={copyToVisible} disabled={!onCopyToVisible || copyTargetCount === 0 || Boolean(busy)}>
        <Copy size={14} />
        {busy === "copy" ? "复制中" : `复制到当前列表 ${copyTargetCount} 张`}
      </button>
      {controller.presetStatus && <p className="adjust-preset-status">{controller.presetStatus}</p>}
    </section>
  );
}

function HistogramPanel({ histogram, status }: { histogram: RgbHistogram | null; status: string }) {
  const maxCount = Math.max(1, histogram?.max_count || 0);
  return (
    <section className="adjust-histogram" aria-label="调整后 RGB 直方图">
      <div className="adjust-histogram-header">
        <strong>直方图</strong>
        <span>{status}</span>
      </div>
      {histogram ? (
        <svg className="histogram-canvas" viewBox={`0 0 ${HISTOGRAM_WIDTH} ${HISTOGRAM_HEIGHT}`} role="img" aria-label="最终输出 RGB 通道直方图" preserveAspectRatio="none">
          <path d={`M 0 ${HISTOGRAM_HEIGHT * 0.75} H ${HISTOGRAM_WIDTH}`} className="histogram-grid" />
          <path d={`M 0 ${HISTOGRAM_HEIGHT * 0.5} H ${HISTOGRAM_WIDTH}`} className="histogram-grid" />
          <path d={`M 0 ${HISTOGRAM_HEIGHT * 0.25} H ${HISTOGRAM_WIDTH}`} className="histogram-grid" />
          <g className="histogram-bars histogram-red">{histogramBars(histogram.r, maxCount)}</g>
          <g className="histogram-bars histogram-green">{histogramBars(histogram.g, maxCount)}</g>
          <g className="histogram-bars histogram-blue">{histogramBars(histogram.b, maxCount)}</g>
          <path d={histogramLinePath(histogram.r, maxCount)} className="histogram-outline histogram-red" style={{ fill: "none" }} />
          <path d={histogramLinePath(histogram.g, maxCount)} className="histogram-outline histogram-green" style={{ fill: "none" }} />
          <path d={histogramLinePath(histogram.b, maxCount)} className="histogram-outline histogram-blue" style={{ fill: "none" }} />
        </svg>
      ) : (
        <div className="histogram-empty">等待调整后预览</div>
      )}
      <div className="histogram-scale" aria-hidden="true">
        <span>0</span>
        <span>128</span>
        <span>255</span>
      </div>
    </section>
  );
}

function histogramBars(values: number[], maxCount: number) {
  return values.slice(0, HISTOGRAM_WIDTH).map((count, index) => {
    const height = histogramDisplayHeight(count, maxCount);
    if (height <= 0) return null;
    return <rect key={index} x={index} y={HISTOGRAM_HEIGHT - height} width={1.05} height={height} />;
  });
}

function histogramLinePath(values: number[], maxCount: number) {
  return values
    .slice(0, HISTOGRAM_WIDTH)
    .map((count, index) => {
      const x = (index / (HISTOGRAM_WIDTH - 1)) * HISTOGRAM_WIDTH;
      const height = histogramDisplayHeight(count, maxCount);
      const y = HISTOGRAM_HEIGHT - height;
      return `${index === 0 ? "M" : "L"} ${x.toFixed(2)} ${y.toFixed(2)}`;
    })
    .join(" ");
}

function histogramDisplayHeight(count: number, maxCount: number) {
  if (maxCount <= 0) return 0;
  const linear = Math.max(0, count) / maxCount;
  if (linear < HISTOGRAM_NOISE_FLOOR_RATIO) return 0;
  const normalized = Math.log1p(linear * HISTOGRAM_LOG_STRENGTH) / Math.log1p(HISTOGRAM_LOG_STRENGTH);
  return Math.max(0, Math.min(1, normalized)) * (HISTOGRAM_HEIGHT - 4) + 2;
}

function AdjustmentGroup({ title, onReset, children }: { title: string; onReset: () => void; children: ReactNode }) {
  return (
    <section className="adjust-group">
      <div className="adjust-group-header">
        <span>{title}</span>
        <button onClick={onReset} title={`重置${title}`}>
          <RotateCcw size={13} />
        </button>
      </div>
      {children}
    </section>
  );
}

function AdjustmentSlider({
  label,
  value,
  min,
  max,
  step = 1,
  unit,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  unit?: string;
  onChange: (value: number) => void;
}) {
  return (
    <label className="adjust-slider">
      <span>{label}</span>
      <input aria-label={label} type="range" min={min} max={max} step={step} value={value} onChange={(event) => onChange(Number(event.target.value))} />
      <span className="adjust-number">
        <input
          aria-label={`${label}数值`}
          type="number"
          min={min}
          max={max}
          step={step}
          value={formatNumber(value)}
          onChange={(event) => onChange(Number(event.target.value))}
        />
        {unit && <em>{unit}</em>}
      </span>
    </label>
  );
}

function CurveEditor({ points, onChange }: { points: AdjustmentCurvePoint[]; onChange: (points: AdjustmentCurvePoint[]) => void }) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [dragIndex, setDragIndex] = useState<number | null>(null);
  const sorted = normalizeCurve(points);
  const smoothPath = curvePathFromSamples(monotoneCurveSamples(sorted, 96));

  function pointerPoint(event: { clientX: number; clientY: number }, index?: number) {
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect) return { x: 32768, y: 32768 };
    const rawX = Math.round(((event.clientX - rect.left) / Math.max(1, rect.width)) * 65535);
    const rawY = Math.round((1 - (event.clientY - rect.top) / Math.max(1, rect.height)) * 65535);
    if (index !== undefined && index > 0 && index < sorted.length - 1) {
      const minX = sorted[index - 1].x + 1;
      const maxX = sorted[index + 1].x - 1;
      return { x: clampInt(rawX, minX, maxX), y: clampInt(rawY, 0, 65535) };
    }
    return { x: clampInt(rawX, 0, 65535), y: clampInt(rawY, 0, 65535) };
  }

  function updateDrag(event: { clientX: number; clientY: number }, index: number | null = dragIndex) {
    if (index === null || index <= 0 || index >= sorted.length - 1) return;
    const next = [...sorted];
    next[index] = pointerPoint(event, index);
    onChange(next);
  }

  function addPoint(event: ReactMouseEvent<SVGSVGElement>) {
    if (event.detail > 1) return;
    onChange([...sorted, pointerPoint(event)]);
  }

  function handleCirclePointerDown(event: ReactPointerEvent<SVGCircleElement>, index: number) {
    if (index === 0 || index === sorted.length - 1) return;
    event.stopPropagation();
    svgRef.current?.setPointerCapture?.(event.pointerId);
    setDragIndex(index);
    updateDrag(event, index);
  }

  function endDrag(event: ReactPointerEvent<SVGSVGElement>) {
    if (svgRef.current?.hasPointerCapture?.(event.pointerId)) {
      svgRef.current.releasePointerCapture?.(event.pointerId);
    }
    setDragIndex(null);
  }

  return (
    <svg
      ref={svgRef}
      className="curve-canvas"
      viewBox={`0 0 ${CURVE_SIZE} ${CURVE_SIZE}`}
      onClick={addPoint}
      onPointerMove={(event) => updateDrag(event)}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
    >
      <path d={`M 0 ${CURVE_SIZE} L ${CURVE_SIZE} 0`} className="curve-reference" />
      <path d={smoothPath} className="curve-line" />
      {sorted.map((point, index) => (
        <circle
          key={`curve-point-${index}`}
          cx={(point.x / 65535) * CURVE_SIZE}
          cy={CURVE_SIZE - (point.y / 65535) * CURVE_SIZE}
          r={index === 0 || index === sorted.length - 1 ? 3 : 5}
          className={index === 0 || index === sorted.length - 1 ? "curve-point locked" : "curve-point"}
          onPointerDown={(event) => handleCirclePointerDown(event, index)}
          onClick={(event) => event.stopPropagation()}
          onDoubleClick={(event) => {
            event.stopPropagation();
            if (index === 0 || index === sorted.length - 1) return;
            onChange(sorted.filter((_, pointIndex) => pointIndex !== index));
          }}
        />
      ))}
    </svg>
  );
}

export function monotoneCurveSamples(points: AdjustmentCurvePoint[], sampleCount: number): AdjustmentCurvePoint[] {
  const normalized = normalizeCurve(points);
  if (normalized.length <= 2) {
    return Array.from({ length: sampleCount + 1 }, (_, index) => {
      const x = Math.round((index / sampleCount) * 65535);
      return { x, y: x };
    });
  }
  const xs = normalized.map((point) => point.x);
  const ys = normalized.map((point) => point.y);
  const slopes = monotoneSlopes(xs, ys);
  const samples: AdjustmentCurvePoint[] = [];
  for (let sample = 0; sample <= sampleCount; sample += 1) {
    const x = (sample / sampleCount) * 65535;
    let segment = xs.findIndex((value, index) => index < xs.length - 1 && x >= value && x <= xs[index + 1]);
    if (segment < 0) segment = xs.length - 2;
    const h = Math.max(1, xs[segment + 1] - xs[segment]);
    const t = (x - xs[segment]) / h;
    const h00 = 2 * t * t * t - 3 * t * t + 1;
    const h10 = t * t * t - 2 * t * t + t;
    const h01 = -2 * t * t * t + 3 * t * t;
    const h11 = t * t * t - t * t;
    const y = h00 * ys[segment] + h10 * h * slopes[segment] + h01 * ys[segment + 1] + h11 * h * slopes[segment + 1];
    samples.push({ x: Math.round(x), y: clampInt(Math.round(y), 0, 65535) });
  }
  return samples;
}

function monotoneSlopes(xs: number[], ys: number[]) {
  const deltas = xs.slice(1).map((x, index) => (ys[index + 1] - ys[index]) / Math.max(1, x - xs[index]));
  const slopes = new Array(xs.length).fill(0);
  slopes[0] = deltas[0] || 0;
  slopes[slopes.length - 1] = deltas[deltas.length - 1] || 0;
  for (let index = 1; index < slopes.length - 1; index += 1) {
    const left = deltas[index - 1] || 0;
    const right = deltas[index] || 0;
    if (left === 0 || right === 0 || Math.sign(left) !== Math.sign(right)) {
      slopes[index] = 0;
    } else {
      slopes[index] = (2 * left * right) / (left + right);
    }
  }
  return slopes;
}

function curvePathFromSamples(samples: AdjustmentCurvePoint[]) {
  return samples
    .map((point, index) => {
      const x = (point.x / 65535) * CURVE_SIZE;
      const y = CURVE_SIZE - (point.y / 65535) * CURVE_SIZE;
      return `${index === 0 ? "M" : "L"} ${x.toFixed(2)} ${y.toFixed(2)}`;
    })
    .join(" ");
}

function baselineLabel(source: string) {
  if (source.includes("rawpy")) return "RAW 相机白平衡";
  if (source.includes("exif")) return "EXIF 色温";
  return "默认值";
}

function formatNumber(value: number) {
  return Number.isInteger(value) ? String(value) : value.toFixed(2);
}

function clampInt(value: number, min: number, max: number) {
  if (!Number.isFinite(value)) return min;
  return Math.max(min, Math.min(max, value));
}

export { identityCurve };
