import type { Asset, BulkCollectionItemsResponse, CollectionInfo, CollectionWithItemsResponse, TagInfo } from "../types";
import { request } from "./client";

export const searchApi = {
  tags: () => request<TagInfo[]>("/api/tags"),
  collections: () => request<CollectionInfo[]>("/api/collections"),
  createCollection: (name: string) =>
    request<CollectionInfo>("/api/collections", {
      method: "POST",
      body: JSON.stringify({ name }),
    }),
  addToCollection: (collection_id: string, asset_id: string) =>
    request<{ collection_id: string; asset_id: string }>(`/api/collections/${collection_id}/items`, {
      method: "POST",
      body: JSON.stringify({ asset_id }),
    }),
  bulkAddToCollection: (collection_id: string, asset_ids: string[]) =>
    request<BulkCollectionItemsResponse>(`/api/collections/${collection_id}/items/bulk`, {
      method: "POST",
      body: JSON.stringify({ asset_ids }),
    }),
  createCollectionWithItems: (name: string, asset_ids: string[]) =>
    request<CollectionWithItemsResponse>("/api/collections/with-items", {
      method: "POST",
      body: JSON.stringify({ name, asset_ids }),
    }),
  searchText: (
    query: string,
    limit = 40,
    min_score?: number,
    media_types: string[] = [],
    scope: { root_id?: string; folder_path?: string } = {},
  ) =>
    request<Asset[]>("/api/search/text", {
      method: "POST",
      body: JSON.stringify({ query, limit, min_score, media_types, root_id: scope.root_id || null, folder_path: scope.folder_path || null }),
    }),
  searchSimilar: (
    asset_id: string,
    limit = 40,
    min_score?: number,
    media_types: string[] = [],
    scope: { root_id?: string; folder_path?: string } = {},
  ) =>
    request<Asset[]>("/api/search/similar", {
      method: "POST",
      body: JSON.stringify({ asset_id, limit, min_score, media_types, root_id: scope.root_id || null, folder_path: scope.folder_path || null }),
    }),
};
