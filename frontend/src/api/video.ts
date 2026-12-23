import type { Asset, VideoLutStatus, VideoShotsResponse } from "../types";
import { request } from "./client";

export type VideoStageName = "proxy" | "shot-detect" | "keyframes" | "embeddings" | "cleanup-proxies";

export type VideoProcessPayload = {
  root_id?: string | null;
  folder_path?: string | null;
  asset_id?: string | null;
  limit?: number | null;
  force?: boolean;
  shot_detector?: string | null;
  cut_threshold?: number | null;
  gradual_threshold?: number | null;
  min_shot_frames?: number | null;
  merge_gap_frames?: number | null;
  sample_interval_seconds?: number | null;
  min_segment_seconds?: number | null;
  target_segment_seconds?: number | null;
  max_segment_seconds?: number | null;
  keyframes_per_segment?: number | null;
};

export const videoApi = {
  processVideos: (payload: VideoProcessPayload) =>
    request<{ queued: boolean; root_id?: string | null; asset_id?: string | null; job_id?: string }>("/api/videos/process", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  processVideoStage: (stage: VideoStageName, payload: VideoProcessPayload) =>
    request<{ queued: boolean; stage: string; root_id?: string | null; asset_id?: string | null; job_id?: string }>(`/api/videos/${stage}`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  generateVideoProxy: (asset_id: string) =>
    request<{ asset_id: string; status: "ready" | "queued" | "failed"; cached?: boolean; error?: string }>(`/api/videos/${asset_id}/proxy`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  videoShots: (asset_id: string) => request<VideoShotsResponse>(`/api/videos/${asset_id}/shots`),
  videoLutStatus: () => request<VideoLutStatus>("/api/video-luts/status"),
  setVideoLut: (asset_id: string, lut_file: string | null) =>
    request<Asset>(`/api/videos/${asset_id}/lut`, {
      method: "POST",
      body: JSON.stringify({ lut_file }),
    }),
};
