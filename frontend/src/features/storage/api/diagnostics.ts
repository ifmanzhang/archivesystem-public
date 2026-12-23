import type { DiagnosticActionPlan, DiagnosticReport, DiagnosticReportSaveResult } from "../models";
import { request } from "../../../api/client";

export type DiagnosticPlanPayload = {
  root_id?: string | null;
  folder_path?: string | null;
  types?: string[] | null;
  vacuum?: boolean;
};

export const diagnosticsApi = {
  diagnostics: () => request<DiagnosticReport>("/api/diagnostics"),
  createDiagnosticPlan: (actionId: string, payload: DiagnosticPlanPayload = {}) =>
    request<DiagnosticActionPlan>(`/api/diagnostics/actions/${encodeURIComponent(actionId)}/plan`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  executeDiagnosticPlan: (actionId: string, payload: { plan_id: string; plan_hash: string; selected_item_ids?: string[] | null }) =>
    request<DiagnosticActionPlan>(`/api/diagnostics/actions/${encodeURIComponent(actionId)}/execute`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  saveDiagnosticReport: (payload: { report: DiagnosticReport; desktop_status?: Record<string, unknown> | null }) =>
    request<DiagnosticReportSaveResult>("/api/diagnostics/reports", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
