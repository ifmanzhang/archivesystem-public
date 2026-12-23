import type { LibraryRoot, LibraryRootTree, RelinkCandidate } from "../types";
import { request, sanitizeRoot } from "./client";

export const rootsApi = {
  roots: async () => (await request<LibraryRoot[]>("/api/roots")).map(sanitizeRoot),
  rootTree: async (mediaTypes?: string[]) => {
    const query = mediaTypes?.length ? `?media_types=${encodeURIComponent(mediaTypes.join(","))}` : "";
    return (await request<LibraryRootTree[]>(`/api/roots/tree${query}`)).map(sanitizeRoot);
  },
  addRoot: (path: string) =>
    request<LibraryRoot>("/api/roots", {
      method: "POST",
      body: JSON.stringify({ path }),
    }),
  removeRoot: (root_id: string, purge_generated = false) =>
    request<{
      root_id: string;
      removed: boolean;
      purged: boolean;
      deleted_embeddings?: number;
      deleted_artifacts?: number;
    }>(`/api/roots/${root_id}?purge_generated=${purge_generated ? "true" : "false"}`, {
      method: "DELETE",
    }),
  locateRoot: (root_id: string, path: string, auto_update_children = true) =>
    request<LibraryRoot & { relink_stats?: Record<string, number> }>(`/api/roots/${root_id}/locate`, {
      method: "POST",
      body: JSON.stringify({ path, auto_update_children }),
    }),
  relinkScanByFilename: (payload: { root_id: string; search_path: string; folder_path?: string }) =>
    request<{ created_candidates: number; conflicts: number; checked_assets: number }>("/api/relink/scan", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  relinkScanByHash: (payload: { root_id: string; search_path: string; folder_path?: string; algorithm?: string }) =>
    request<{ created_candidates: number; conflicts: number; checked_files: number; checked_assets: number }>("/api/relink/hash-scan", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  relinkCandidates: (root_id?: string, status = "pending") => {
    const query = new URLSearchParams();
    if (root_id) query.set("root_id", root_id);
    if (status) query.set("status", status);
    return request<RelinkCandidate[]>(`/api/relink/candidates?${query.toString()}`);
  },
  acceptRelinkCandidate: (candidate_id: string) =>
    request<RelinkCandidate>(`/api/relink/candidates/${candidate_id}/accept`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  rejectRelinkCandidate: (candidate_id: string) =>
    request<RelinkCandidate>(`/api/relink/candidates/${candidate_id}/reject`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
};
