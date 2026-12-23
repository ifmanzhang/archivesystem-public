import type { Asset, LibraryRoot } from "../types";

export type SortBy = "similarity" | "filename" | "shot_at" | "file_format" | "media_type" | "file_size" | "updated_at";
export type SortDir = "asc" | "desc";

export function basename(path: string) {
  return path.split(/[\\/]/).pop() || path;
}

export function currentDirectoryTitle(root: LibraryRoot | undefined, folderPath: string) {
  if (folderPath) return basename(folderPath);
  if (root) return root.display_name;
  return "图库";
}

export function assetItemKey(asset?: Asset | null) {
  if (!asset) return "";
  return asset.segment_id || asset.asset_id;
}

export function sortAssets(assets: Asset[], sortBy: SortBy, sortDir: SortDir) {
  const direction = sortDir === "asc" ? 1 : -1;
  const byName = (left: Asset, right: Asset) => basename(left.relative_path).localeCompare(basename(right.relative_path), "zh-Hans", { numeric: true });
  const textValue = (value?: string | null) => (value || "").toLowerCase();
  const nullLastText = (left?: string | null, right?: string | null) => {
    const leftMissing = !left;
    const rightMissing = !right;
    if (leftMissing && rightMissing) return 0;
    if (leftMissing) return 1;
    if (rightMissing) return -1;
    return textValue(left).localeCompare(textValue(right), "zh-Hans", { numeric: true }) * direction;
  };
  const nullLastNumber = (left?: number, right?: number) => {
    const leftMissing = left === undefined || left === null || Number.isNaN(left);
    const rightMissing = right === undefined || right === null || Number.isNaN(right);
    if (leftMissing && rightMissing) return 0;
    if (leftMissing) return 1;
    if (rightMissing) return -1;
    return ((left as number) - (right as number)) * direction;
  };

  return [...assets].sort((left, right) => {
    let compared = 0;
    if (sortBy === "similarity") compared = nullLastNumber(left.score, right.score);
    if (sortBy === "filename") compared = byName(left, right) * direction;
    if (sortBy === "shot_at") compared = nullLastText(left.shot_at, right.shot_at);
    if (sortBy === "file_format") compared = nullLastText(left.file_format, right.file_format);
    if (sortBy === "media_type") compared = nullLastText(left.media_type, right.media_type);
    if (sortBy === "file_size") compared = nullLastNumber(left.size_bytes, right.size_bytes);
    if (sortBy === "updated_at") compared = nullLastText(left.updated_at, right.updated_at);
    if (compared !== 0) return compared;
    return byName(left, right);
  });
}

export function clampPercent(value: string) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return 1;
  return Math.min(100, Math.max(1, Math.round(parsed)));
}

export function clampColumns(value: string) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return 6;
  return Math.min(10, Math.max(3, Math.round(parsed)));
}

export function assetTitle(asset: Asset) {
  return basename(asset.relative_path);
}

export function videoSegmentBadge(asset: Asset) {
  if (asset.media_type !== "video" || !asset.segment_id || !asset.segment_label) return "";
  const index = asset.shot_index ?? segmentIndexFromLabel(asset.segment_label);
  if (index === null || index === undefined) return "";
  return `子镜头-${String(index + 1).padStart(3, "0")}`;
}

function segmentIndexFromLabel(label?: string) {
  if (!label) return null;
  const match = label.match(/(\d+)/);
  if (!match) return null;
  const parsed = Number(match[1]);
  return Number.isFinite(parsed) ? Math.max(0, parsed - 1) : null;
}
