import type { DirectoryListing, DirectoryPick, Status } from "../types";
import { request } from "./client";

export const systemApi = {
  status: () => request<Status>("/api/status"),
  unlock: (passphrase?: string) =>
    request<{ unlocked: boolean }>("/api/unlock", {
      method: "POST",
      body: JSON.stringify({ passphrase }),
    }),
  directories: (path?: string | null) => {
    const query = path ? `?path=${encodeURIComponent(path)}` : "";
    return request<DirectoryListing>(`/api/filesystem/directories${query}`);
  },
  pickDirectory: (initialPath?: string | null) =>
    request<DirectoryPick>("/api/filesystem/pick-directory", {
      method: "POST",
      body: JSON.stringify({ initial_path: initialPath || null }),
    }),
};
