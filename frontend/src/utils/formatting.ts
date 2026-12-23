import type { CopyJobItemStatus } from "../types";

export function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let value = bytes / 1024;
  let unit = units[0];
  for (let index = 1; value >= 1024 && index < units.length; index += 1) {
    value /= 1024;
    unit = units[index];
  }
  return `${value.toFixed(value >= 10 ? 0 : 1)} ${unit}`;
}

export function formatDate(value?: string | null) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

export function formatTimecode(ms?: number | null) {
  if (ms === undefined || ms === null || Number.isNaN(Number(ms))) return "--:--";
  const total = Math.max(0, Math.floor(Number(ms) / 1000));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  const core = `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
  return hours ? `${hours}:${core}` : core;
}

export function copyStatusLabel(status: CopyJobItemStatus) {
  const labels: Record<CopyJobItemStatus, string> = {
    pending: "等待",
    copying: "拷贝中",
    verifying: "校验中",
    verified: "已校验",
    conflict: "目标已存在",
    source_changed: "源文件变化",
    hash_mismatch: "校验不一致",
    read_error: "读取失败",
    write_error: "写入失败",
    cancelled: "已取消",
    skipped_link: "跳过链接",
    skipped_unsupported: "跳过不支持",
  };
  return labels[status] || status;
}

export function formatExifSummary(metadata?: Record<string, string>) {
  if (!metadata) return "无 EXIF";
  const iso = metadataValue(metadata, ["iso", "ISO"]);
  const aperture = metadataValue(metadata, ["aperture", "f_number", "fnumber", "FNumber"]);
  const shutter = metadataValue(metadata, ["exposure_time", "ExposureTime", "shutter_speed"]);
  const focal = metadataValue(metadata, ["focal_length", "FocalLength", "focallength"]);
  const parts = [
    iso ? `ISO ${iso}` : "",
    aperture ? formatAperture(aperture) : "",
    shutter ? formatShutterSpeed(shutter) : "",
    focal ? formatFocalLength(focal) : "",
  ].filter(Boolean);
  return parts.length ? parts.join(" · ") : "无 EXIF";
}

function metadataValue(metadata: Record<string, string>, keys: string[]) {
  const normalized = new Map(Object.entries(metadata).map(([key, value]) => [key.toLowerCase().replace(/[^a-z0-9]/g, ""), value]));
  for (const key of keys) {
    const direct = metadata[key];
    if (direct !== undefined && direct !== null && String(direct).trim()) return String(direct).trim();
    const normalizedValue = normalized.get(key.toLowerCase().replace(/[^a-z0-9]/g, ""));
    if (normalizedValue !== undefined && normalizedValue !== null && String(normalizedValue).trim()) return String(normalizedValue).trim();
  }
  return "";
}

function rationalNumber(value: string) {
  const raw = String(value).trim();
  const match = raw.match(/^(-?\d+(?:\.\d+)?)\s*\/\s*(-?\d+(?:\.\d+)?)/);
  if (match) {
    const numerator = Number(match[1]);
    const denominator = Number(match[2]);
    if (Number.isFinite(numerator) && Number.isFinite(denominator) && denominator !== 0) return numerator / denominator;
  }
  const numeric = Number(raw.replace(/[a-z]+$/i, "").trim());
  return Number.isFinite(numeric) ? numeric : null;
}

function formatAperture(value: string) {
  const cleaned = String(value).replace(/^f\/?/i, "").trim();
  const numeric = rationalNumber(cleaned);
  if (numeric && numeric > 0) {
    const rounded = Math.round(numeric * 10) / 10;
    return `f/${Number.isInteger(rounded) ? rounded.toFixed(0) : rounded}`;
  }
  return cleaned ? `f/${cleaned}` : "";
}

function formatFocalLength(value: string) {
  const numeric = rationalNumber(String(value).replace(/mm/i, "").trim());
  if (Number.isFinite(numeric)) {
    const normalized = (numeric as number) > 0 && (numeric as number) < 1 ? (numeric as number) * 100 : (numeric as number);
    const rounded = Math.round(normalized * 10) / 10;
    return `${Number.isInteger(rounded) ? rounded.toFixed(0) : rounded}mm`;
  }
  return String(value).toLowerCase().includes("mm") ? String(value).trim() : `${String(value).trim()}mm`;
}

function formatShutterSpeed(value: string) {
  const raw = String(value).trim();
  if (!raw) return "";
  if (raw.includes("/")) {
    const numeric = rationalNumber(raw);
    if (numeric && numeric > 0 && numeric < 1) {
      const denominator = Math.round(1 / numeric);
      return `1/${denominator}s`;
    }
    return raw.endsWith("s") ? raw : `${raw}s`;
  }
  const numeric = rationalNumber(raw.replace(/s$/i, ""));
  if (!Number.isFinite(numeric)) return raw;
  if ((numeric as number) <= 0) return "";
  if ((numeric as number) > 0 && (numeric as number) < 1) {
    const denominator = Math.round(1 / (numeric as number));
    return `1/${denominator}s`;
  }
  return `${Number.isInteger(numeric as number) ? (numeric as number).toFixed(0) : (numeric as number).toFixed(2)}s`;
}
