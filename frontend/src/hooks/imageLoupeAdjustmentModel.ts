import type { AdjustmentBaseline, AdjustmentCurvePoint, ImageAdjustments } from "../types";

export function defaultAdjustmentBaseline(): AdjustmentBaseline {
  return { temperature_kelvin: 5200, tint: 0, source: "fallback", working_domain: "scene-linear" };
}

export function identityCurve() {
  return [
    { x: 0, y: 0 },
    { x: 32768, y: 32768 },
    { x: 65535, y: 65535 },
  ];
}

export function defaultImageAdjustments(baseline: AdjustmentBaseline = defaultAdjustmentBaseline()): ImageAdjustments {
  return {
    temperature_kelvin: baseline.temperature_kelvin,
    tint: baseline.tint,
    exposure_ev: 0,
    contrast: 0,
    saturation: 0,
    curves: {
      luma: identityCurve(),
      r: identityCurve(),
      g: identityCurve(),
      b: identityCurve(),
    },
  };
}

export function normalizeClientAdjustments(
  adjustments?: Partial<ImageAdjustments> & Record<string, unknown>,
  baseline = defaultAdjustmentBaseline(),
): ImageAdjustments {
  const defaults = defaultImageAdjustments(baseline);
  return {
    temperature_kelvin: clampNumber(Number(adjustments?.temperature_kelvin ?? adjustments?.temperature ?? defaults.temperature_kelvin), 2000, 50000),
    tint: clampNumber(Number(adjustments?.tint ?? defaults.tint), -150, 150),
    exposure_ev: clampNumber(Number(adjustments?.exposure_ev ?? adjustments?.exposure ?? defaults.exposure_ev), -5, 5),
    contrast: clampNumber(Number(adjustments?.contrast ?? defaults.contrast), -100, 100),
    saturation: clampNumber(Number(adjustments?.saturation ?? defaults.saturation), -100, 100),
    curves: {
      luma: normalizeCurve(adjustments?.curves?.luma ?? defaults.curves.luma),
      r: normalizeCurve(adjustments?.curves?.r ?? defaults.curves.r),
      g: normalizeCurve(adjustments?.curves?.g ?? defaults.curves.g),
      b: normalizeCurve(adjustments?.curves?.b ?? defaults.curves.b),
    },
  };
}

export function normalizeBaseline(baseline?: Partial<AdjustmentBaseline>): AdjustmentBaseline {
  const defaults = defaultAdjustmentBaseline();
  return {
    temperature_kelvin: clampNumber(Number(baseline?.temperature_kelvin ?? defaults.temperature_kelvin), 2000, 50000),
    tint: clampNumber(Number(baseline?.tint ?? defaults.tint), -150, 150),
    source: String(baseline?.source || defaults.source),
    working_domain: String(baseline?.working_domain || defaults.working_domain),
  };
}

export function normalizeCurve(points: AdjustmentCurvePoint[]) {
  const byX = new Map<number, number>();
  byX.set(0, 0);
  byX.set(65535, 65535);
  for (const point of points.slice(0, 16)) {
    const x = clampInt(Math.round(point.x), 0, 65535);
    const y = clampInt(Math.round(point.y), 0, 65535);
    byX.set(x, x === 0 || x === 65535 ? x : y);
  }
  const interior = Array.from(byX.entries())
    .filter(([x]) => x !== 0 && x !== 65535)
    .sort((left, right) => left[0] - right[0])
    .slice(0, 14);
  return [[0, 0], ...interior, [65535, 65535]].map(([x, y]) => ({ x, y }));
}

function clampNumber(value: number, min: number, max: number) {
  if (!Number.isFinite(value)) return min;
  return Math.max(min, Math.min(max, value));
}

function clampInt(value: number, min: number, max: number) {
  if (!Number.isFinite(value)) return min;
  return Math.max(min, Math.min(max, value));
}
