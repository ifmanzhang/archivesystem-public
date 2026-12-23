import { API_BASE } from "./client";

export const mediaUrlsApi = {
  thumbnailUrl: (asset_id: string) => `${API_BASE}/api/assets/${asset_id}/thumbnail`,
  previewUrl: (asset_id: string) => `${API_BASE}/api/assets/${asset_id}/preview`,
  adjustedPreviewUrl: (asset_id: string) => `${API_BASE}/api/assets/${asset_id}/adjusted-preview`,
  videoProxyUrl: (asset_id: string) => `${API_BASE}/api/videos/${asset_id}/proxy`,
  videoKeyframeUrl: (asset_id: string, segment_id?: string, version?: string) => {
    const query = new URLSearchParams();
    if (segment_id) query.set("segment_id", segment_id);
    if (version) query.set("v", version);
    const suffix = query.toString();
    return `${API_BASE}/api/videos/${asset_id}/keyframe${suffix ? `?${suffix}` : ""}`;
  },
  videoStreamUrl: (asset_id: string) => `${API_BASE}/api/videos/${asset_id}/stream`,
};
