import type { ImportPreflightExecuteResult, ImportPreflightGroup, ImportPreflightPlan } from "../types";
import { API_BASE, queryString, request } from "./client";

export const importPreflightApi = {
  createPlan: (payload: { root_path: string; media_types?: string[]; include_jpegs?: boolean; dedupe_strategy?: string }) =>
    request<ImportPreflightPlan>("/api/import-preflight/plan", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  executePlan: (payload: { plan_id: string; plan_hash: string; update_changed_files: boolean }) =>
    request<ImportPreflightExecuteResult>("/api/import-preflight/execute", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  groupItems: (plan_id: string, category: string, offset = 0, limit = 80) =>
    request<ImportPreflightGroup>(`/api/import-preflight/plans/${plan_id}/groups/${category}${queryString({ offset, limit })}`),
  itemPreviewUrl: (item_id: string) => `${API_BASE}/api/import-preflight/items/${item_id}/preview`,
};
