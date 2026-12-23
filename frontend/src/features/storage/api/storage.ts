import type {
  ArchivePackagePlan,
  ArchivePackageRestorePreflight,
  CleanupPlan,
  StorageHealth,
  StorageMaintenance,
  StorageReconcile,
  StorageSummary,
} from "../models";
import { queryString, request } from "../../../api/client";

export const storageApi = {
  storageSummary: (root_id?: string, folder_path = "") =>
    request<StorageSummary>(`/api/storage/summary${queryString({ root_id, folder_path })}`),
  storageHealth: (root_id?: string, folder_path = "") =>
    request<StorageHealth>(`/api/storage/health${queryString({ root_id, folder_path })}`),
  storageReconcile: (params: { verify_vectors?: boolean; limit?: number } = {}) =>
    request<StorageReconcile>(
      `/api/storage/reconcile${queryString({ verify_vectors: params.verify_vectors ? "true" : undefined, limit: params.limit })}`,
    ),
  runStorageMaintenance: (payload: {
    keep_recent_jobs?: number;
    checkpoint?: boolean;
    vacuum?: boolean;
    cleanup_temp_video_proxies?: boolean;
    cleanup_legacy_video_proxies?: boolean;
  } = {}) =>
    request<StorageMaintenance>("/api/storage/maintenance", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  createCleanupPlan: (payload: { root_id?: string | null; folder_path?: string | null; types: string[] }) =>
    request<CleanupPlan>("/api/storage/cleanup/plan", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  executeCleanupPlan: (payload: { plan_id: string; plan_hash: string }) =>
    request<CleanupPlan>("/api/storage/cleanup/execute", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  createArchivePackagePlan: () =>
    request<ArchivePackagePlan>("/api/archive-packages/plan", {
      method: "POST",
      body: JSON.stringify({}),
    }),
  executeArchivePackagePlan: (payload: { plan_id: string; plan_hash: string }) =>
    request<ArchivePackagePlan>("/api/archive-packages/execute", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  archivePackageRestorePreflight: (payload: { package_path: string }) =>
    request<ArchivePackageRestorePreflight>("/api/archive-packages/restore-preflight", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
