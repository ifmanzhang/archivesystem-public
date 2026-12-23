export type DesktopServiceStatus = {
  backend_ready: boolean;
  qdrant_ready: boolean;
  backend_port: number;
  qdrant_port: number;
  api_url: string;
  log_dir: string;
  backend_log: string;
  qdrant_log: string;
};

export type NativePlayerStatus = {
  available: boolean;
  playing: boolean;
  asset_id?: string | null;
  time_pos_ms?: number | null;
  duration_ms?: number | null;
  codec?: string | null;
  resolution?: string | null;
  bit_depth?: string | null;
  chroma_format?: string | null;
  decode_path: string;
  renderer: string;
  dropped_frames?: number | null;
  hwdec: string;
  volume: number;
  muted: boolean;
  lut_enabled: boolean;
  lut_available: boolean;
  lut_name?: string | null;
  lut_path_status: string;
  filter_path: string;
  error?: string | null;
};

type TauriWindow = Window & {
  __TAURI_INTERNALS__?: unknown;
  __TAURI__?: unknown;
};

function hasTauriRuntime() {
  if (typeof window === "undefined") return false;
  const currentWindow = window as TauriWindow;
  return "__TAURI_INTERNALS__" in currentWindow || "__TAURI__" in currentWindow;
}

async function invokeCommand<T>(command: string, args?: Record<string, unknown>): Promise<T> {
  const { invoke } = await import("@tauri-apps/api/core");
  return invoke<T>(command, args);
}

export const runtime = {
  isDesktop: hasTauriRuntime,

  apiBaseUrl() {
    const origin = typeof window !== "undefined" ? window.location.origin : "";
    const configured = import.meta.env.VITE_API_BASE_URL || "";
    if (configured) return configured;
    if (hasTauriRuntime()) {
      return "http://127.0.0.1:8001";
    }
    if (/^http:\/\/(127\.0\.0\.1|localhost):51\d{2}$/.test(origin)) return "";
    return "";
  },

  async startServices() {
    if (!hasTauriRuntime()) return null;
    return invokeCommand<DesktopServiceStatus>("start_services");
  },

  async stopServices() {
    if (!hasTauriRuntime()) return null;
    return invokeCommand<DesktopServiceStatus>("stop_services");
  },

  async serviceStatus() {
    if (!hasTauriRuntime()) return null;
    return invokeCommand<DesktopServiceStatus>("service_status");
  },

  async pickDirectory(initialPath?: string | null) {
    if (!hasTauriRuntime()) return null;
    const path = await invokeCommand<string | null>("pick_directory", {
      initialPath: initialPath || null,
      initial_path: initialPath || null,
    });
    return path ? { path } : { path: null };
  },

  async pickDirectories(initialPath?: string | null) {
    if (!hasTauriRuntime()) return null;
    const paths = await invokeCommand<string[]>("pick_directories", {
      initialPath: initialPath || null,
      initial_path: initialPath || null,
    });
    return { paths };
  },

  async openLogFolder() {
    if (!hasTauriRuntime()) return;
    await invokeCommand<void>("open_log_folder");
  },

  async openReportsFolder() {
    if (!hasTauriRuntime()) return;
    await invokeCommand<void>("open_reports_folder");
  },

  async revealAssetInExplorer(assetId: string) {
    if (!hasTauriRuntime()) return null;
    return invokeCommand<void>("reveal_asset_in_explorer", { assetId, asset_id: assetId });
  },

  async openFolderInExplorer(rootId: string, folderPath?: string | null) {
    if (!hasTauriRuntime()) return null;
    return invokeCommand<void>("open_folder_in_explorer", {
      rootId,
      root_id: rootId,
      folderPath: folderPath || "",
      folder_path: folderPath || "",
    });
  },

  async nativePlayerOpen(assetId: string, seekMs?: number | null) {
    if (!hasTauriRuntime()) return null;
    return invokeCommand<NativePlayerStatus>("native_player_open", { assetId, asset_id: assetId, seekMs, seek_ms: seekMs ?? null });
  },

  async nativePlayerSetBounds(bounds: { x: number; y: number; width: number; height: number; scaleFactor?: number }) {
    if (!hasTauriRuntime()) return null;
    return invokeCommand<NativePlayerStatus>("native_player_set_bounds", {
      x: bounds.x,
      y: bounds.y,
      width: bounds.width,
      height: bounds.height,
      scaleFactor: bounds.scaleFactor ?? window.devicePixelRatio ?? 1,
      scale_factor: bounds.scaleFactor ?? window.devicePixelRatio ?? 1,
    });
  },

  async nativePlayerPlay() {
    if (!hasTauriRuntime()) return null;
    return invokeCommand<NativePlayerStatus>("native_player_play");
  },

  async nativePlayerPause() {
    if (!hasTauriRuntime()) return null;
    return invokeCommand<NativePlayerStatus>("native_player_pause");
  },

  async nativePlayerSeek(ms: number) {
    if (!hasTauriRuntime()) return null;
    return invokeCommand<NativePlayerStatus>("native_player_seek", { ms });
  },

  async nativePlayerSetVolume(volume: number) {
    if (!hasTauriRuntime()) return null;
    return invokeCommand<NativePlayerStatus>("native_player_set_volume", { volume });
  },

  async nativePlayerSetMuted(muted: boolean) {
    if (!hasTauriRuntime()) return null;
    return invokeCommand<NativePlayerStatus>("native_player_set_muted", { muted });
  },

  async nativePlayerSetLut(enabled: boolean) {
    if (!hasTauriRuntime()) return null;
    return invokeCommand<NativePlayerStatus>("native_player_set_lut", { enabled });
  },

  async nativePlayerStatus() {
    if (!hasTauriRuntime()) return null;
    return invokeCommand<NativePlayerStatus>("native_player_status");
  },

  async nativePlayerClose() {
    if (!hasTauriRuntime()) return null;
    return invokeCommand<NativePlayerStatus>("native_player_close");
  },
};
