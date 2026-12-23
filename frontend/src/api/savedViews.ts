import type { QuickView, SavedView, SavedViewsList } from "../types";
import { request } from "./client";

export type SavedViewPayload = {
  name: string;
  kind?: "saved_search" | "smart_view";
  query_json?: Record<string, unknown>;
  sort_by?: string;
  sort_dir?: "asc" | "desc";
};

export const savedViewsApi = {
  savedViews: () => request<SavedViewsList>("/api/saved-views"),
  builtinSavedViews: () => request<QuickView[]>("/api/saved-views/builtin"),
  createSavedView: (payload: SavedViewPayload) =>
    request<SavedView>("/api/saved-views", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  renameSavedView: (saved_view_id: string, name: string) =>
    request<SavedView>(`/api/saved-views/${saved_view_id}`, {
      method: "PATCH",
      body: JSON.stringify({ name }),
    }),
  deleteSavedView: (saved_view_id: string) =>
    request<void>(`/api/saved-views/${saved_view_id}`, {
      method: "DELETE",
    }),
};
