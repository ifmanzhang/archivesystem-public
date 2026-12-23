import { allAssets, rootTree } from "./mockAssets";
export { mockCopyJob, mockJob } from "./mockJobs";
export { cleanupPlan, diagnosticReport, storageHealth, storageSummary } from "./mockStorage";

export const status = {
  unlocked: true,
  encrypted: false,
  qdrant_collection: "test_collection",
  model_id: "test_model",
  bind_host: "127.0.0.1",
};

export { rootTree };

export function metadataFacets() {
  return {
    camera_makes: [{ value: "Sony", count: 4 }],
    camera_models: [{ value: "Sony A7", count: 4 }],
    lens_models: [{ value: "FE 35", count: 2 }],
    file_formats: [
      { value: "jpg", count: 2 },
      { value: "arw", count: 1 },
      { value: "mp4", count: 1 },
    ],
    scan_statuses: [{ value: "indexed", count: 4 }],
    shot_years: [{ value: "2026", count: 4 }],
    shot_months: [{ value: "2026-01", count: 4 }],
    shot_days: [{ value: "2026-01-01", count: 4 }],
  };
}

export function savedViewsList() {
  return {
    items: [],
    quick_views: [],
  };
}

export function visibleAssetsForFolder(folder: string) {
  return allAssets.filter((item) => !folder || item.relative_path.startsWith(`${folder}/`));
}

export function thumbnailSvg() {
  return `<svg xmlns="http://www.w3.org/2000/svg" width="32" height="24"><rect width="32" height="24" fill="#999"/></svg>`;
}

export function corsHeaders() {
  return {
    "access-control-allow-origin": "*",
    "access-control-allow-methods": "GET,POST,DELETE,OPTIONS",
    "access-control-allow-headers": "content-type",
  };
}
