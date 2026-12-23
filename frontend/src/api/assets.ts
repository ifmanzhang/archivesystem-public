import type {
  AdjustedPreviewResult,
  AdjustmentBatchResult,
  AdjustmentPreset,
  Asset,
  AssetAdjustmentRecord,
  AssetPage,
  BulkCollectionItemsResponse,
  BulkTagMode,
  BulkTagsResponse,
  CollectionWithItemsResponse,
  EmbeddingCoverage,
  ImageAdjustments,
  MetadataCoverage,
  MetadataFacets,
  ThumbnailCoverage,
} from "../types";
import { queryString, request } from "./client";

export type AssetQueryParams = {
  query?: string;
  media_type?: string;
  media_types?: string[];
  tag?: string;
  camera_make?: string;
  camera_model?: string;
  lens_model?: string;
  shot_from?: string;
  shot_to?: string;
  file_format?: string;
  camera_model_include?: string[];
  camera_model_exclude?: string[];
  lens_model_include?: string[];
  lens_model_exclude?: string[];
  file_format_include?: string[];
  file_format_exclude?: string[];
  shot_year_include?: string[];
  shot_year_exclude?: string[];
  shot_month_include?: string[];
  shot_month_exclude?: string[];
  shot_day_include?: string[];
  shot_day_exclude?: string[];
  is_raw?: string;
  scan_status?: string;
  root_id?: string;
  folder_path?: string;
  saved_view_id?: string;
  quick_view_id?: string;
  sort_by?: string;
  sort_dir?: string;
  page?: number;
  page_size?: number;
  cursor?: string;
};

export type CoverageQueryParams = Pick<
  AssetQueryParams,
  | "media_types"
  | "tag"
  | "camera_model_include"
  | "camera_model_exclude"
  | "lens_model_include"
  | "lens_model_exclude"
  | "file_format_include"
  | "file_format_exclude"
  | "shot_year_include"
  | "shot_year_exclude"
  | "shot_month_include"
  | "shot_month_exclude"
  | "shot_day_include"
  | "shot_day_exclude"
  | "root_id"
  | "folder_path"
> & { verify?: boolean };

export const assetsApi = {
  assets: (params: AssetQueryParams) => request<AssetPage>(`/api/assets${queryString(params)}`),
  metadataFacets: (params: { root_id?: string; folder_path?: string; media_types?: string[] } = {}) =>
    request<MetadataFacets>(`/api/metadata/facets${queryString(params)}`),
  embeddingCoverage: (params: CoverageQueryParams = {}) =>
    request<EmbeddingCoverage>(`/api/index/coverage${queryString({ ...params, verify: params.verify ? "true" : undefined })}`),
  thumbnailCoverage: (params: CoverageQueryParams = {}) =>
    request<ThumbnailCoverage>(`/api/thumbnails/coverage${queryString({ ...params, verify: params.verify ? "true" : undefined })}`),
  metadataCoverage: (params: CoverageQueryParams = {}) =>
    request<MetadataCoverage>(`/api/metadata/coverage${queryString(params)}`),
  asset: (asset_id: string) => request<Asset>(`/api/assets/${asset_id}`),
  setTags: (asset_id: string, tags: string[]) =>
    request<Asset>(`/api/assets/${asset_id}/tags`, {
      method: "POST",
      body: JSON.stringify({ tags }),
    }),
  bulkTagAssets: (asset_ids: string[], tags: string[], mode: BulkTagMode = "append") =>
    request<BulkTagsResponse>("/api/assets/tags/bulk", {
      method: "POST",
      body: JSON.stringify({ asset_ids, tags, mode }),
    }),
  fullPreview: (asset_id: string, mode: "best" | "raw_full_decode" = "best") =>
    request<{
      asset_id: string;
      status: "ready" | "failed";
      artifact_type: string;
      size_bytes?: number;
      generation_method?: string | null;
      width?: number | null;
      height?: number | null;
      cached?: boolean;
      error?: string;
    }>(`/api/assets/${asset_id}/full-preview`, {
      method: "POST",
      body: JSON.stringify({ mode }),
    }),
  adjustments: (asset_id: string) => request<AssetAdjustmentRecord>(`/api/assets/${asset_id}/adjustments`),
  saveAdjustments: (asset_id: string, adjustments: ImageAdjustments) =>
    request<AssetAdjustmentRecord>(`/api/assets/${asset_id}/adjustments`, {
      method: "PUT",
      body: JSON.stringify(adjustments),
    }),
  resetAdjustments: (asset_id: string) =>
    request<AssetAdjustmentRecord>(`/api/assets/${asset_id}/adjustments`, {
      method: "DELETE",
    }),
  renderAdjustedPreview: (asset_id: string, adjustments: ImageAdjustments, options: { save?: boolean } = {}) =>
    request<AdjustedPreviewResult>(`/api/assets/${asset_id}/adjusted-preview`, {
      method: "POST",
      body: JSON.stringify({ adjustments, save: options.save ?? true }),
    }),
  applyAdjustmentsToAssets: (asset_id: string, target_asset_ids: string[]) =>
    request<AdjustmentBatchResult>(`/api/assets/${asset_id}/adjustments/apply-to`, {
      method: "POST",
      body: JSON.stringify({ target_asset_ids }),
    }),
  adjustmentPresets: () => request<AdjustmentPreset[]>("/api/adjustment-presets"),
  createAdjustmentPreset: (payload: { name: string; adjustments: ImageAdjustments }) =>
    request<AdjustmentPreset>("/api/adjustment-presets", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteAdjustmentPreset: (preset_id: string) =>
    request<{ preset_id: string; deleted: boolean; name: string }>(`/api/adjustment-presets/${preset_id}`, {
      method: "DELETE",
    }),
  applyAdjustmentPresetToAssets: (preset_id: string, target_asset_ids: string[]) =>
    request<AdjustmentBatchResult>(`/api/adjustment-presets/${preset_id}/apply-to`, {
      method: "POST",
      body: JSON.stringify({ target_asset_ids }),
    }),
  bulkAddCollectionItems: (collection_id: string, asset_ids: string[]) =>
    request<BulkCollectionItemsResponse>(`/api/collections/${collection_id}/items/bulk`, {
      method: "POST",
      body: JSON.stringify({ asset_ids }),
    }),
  createCollectionWithItems: (name: string, asset_ids: string[]) =>
    request<CollectionWithItemsResponse>("/api/collections/with-items", {
      method: "POST",
      body: JSON.stringify({ name, asset_ids }),
    }),
};
