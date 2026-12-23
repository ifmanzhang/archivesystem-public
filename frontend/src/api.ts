import { assetsApi } from "./api/assets";
import { API_BASE } from "./api/client";
import { searchApi } from "./api/catalogSearch";
import { copyApi } from "./api/copy";
import { diagnosticsApi } from "./features/storage/api/diagnostics";
import { imageClustersApi } from "./features/image-clusters/api";
import { importPreflightApi } from "./api/importPreflight";
import { jobsApi } from "./features/jobs/api";
import { mediaUrlsApi } from "./api/mediaUrls";
import { rootsApi } from "./api/roots";
import { savedViewsApi } from "./api/savedViews";
import { storageApi } from "./features/storage/api/storage";
import { systemApi } from "./api/system";
import { videoApi } from "./api/video";

export { assetsApi } from "./api/assets";
export { searchApi } from "./api/catalogSearch";
export { copyApi } from "./api/copy";
export { diagnosticsApi } from "./features/storage/api/diagnostics";
export { imageClustersApi } from "./features/image-clusters/api";
export { importPreflightApi } from "./api/importPreflight";
export { jobsApi } from "./features/jobs/api";
export { mediaUrlsApi } from "./api/mediaUrls";
export { rootsApi } from "./api/roots";
export { savedViewsApi } from "./api/savedViews";
export { storageApi } from "./features/storage/api/storage";
export { systemApi } from "./api/system";
export { videoApi } from "./api/video";

export const api = {
  baseUrl: API_BASE,
  ...systemApi,
  ...rootsApi,
  ...savedViewsApi,
  ...jobsApi,
  ...videoApi,
  ...copyApi,
  ...diagnosticsApi,
  ...imageClustersApi,
  ...importPreflightApi,
  ...assetsApi,
  ...storageApi,
  ...searchApi,
  ...mediaUrlsApi,
};
