export const COLLAPSED_CLUSTER_NODE_LIMIT = 12;
export const MAP_EDGE_LIMIT = 160;
export const MAP_NODE_LIMIT_LOW_ZOOM = 420;
export const MAP_NODE_LIMIT_DEFAULT = 900;
export const MAP_NODE_LIMIT_HIGH_ZOOM = 1800;
export const MAP_MIN_ZOOM = 0.65;
export const MAP_MAX_ZOOM = 2.5;

export function formatCount(value: number | null | undefined) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "0";
  return value.toLocaleString();
}

export function formatPercent(value: number) {
  return `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%`;
}

export function clampUnit(value: number) {
  return clampNumber(value, 0, 1);
}

export function clampNumber(value: number, min: number, max: number) {
  if (!Number.isFinite(value)) return min;
  return Math.min(max, Math.max(min, value));
}

export function mapRenderLimit(zoom: number) {
  if (zoom < 0.9) return MAP_NODE_LIMIT_LOW_ZOOM;
  if (zoom < 1.25) return MAP_NODE_LIMIT_DEFAULT;
  return MAP_NODE_LIMIT_HIGH_ZOOM;
}

export function imageClusterMapMethodLabel(method: string | null | undefined) {
  const normalized = (method || "").toLowerCase();
  if (normalized === "umap") return "UMAP 降维";
  if (normalized === "mds") return "MDS 备用布局";
  return "降维布局";
}
