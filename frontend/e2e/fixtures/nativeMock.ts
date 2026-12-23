import type { Page } from "@playwright/test";
import type { MockOptions } from "./mockState";

export async function installNativeAndBrowserMocks(page: Page, options: MockOptions = {}) {
  await page.addInitScript(
    (nativeOptions) => {
      type NativeCall = { cmd: string; args?: Record<string, unknown> };
      type JobListener = (event: MessageEvent) => void;

      window.confirm = () => true;
      const jobEventUrls: string[] = [];
      const jobEventState = { delivered: 0 };
      Object.defineProperty(window, "__jobEventUrls", { value: jobEventUrls, configurable: true });
      Object.defineProperty(window, "__jobEventsDelivered", { value: jobEventState, configurable: true });

      class MockEventSource {
        url: string;
        readyState = 1;
        onerror: ((event: Event) => void) | null = null;
        private listeners: Record<string, JobListener[]> = {};

        constructor(url: string) {
          this.url = url;
          jobEventUrls.push(url);
          const dispatchJobs = (status: "running" | "paused") => {
            if (this.readyState !== 1) return;
            const jobs = nativeOptions.withJob
              ? [
                  {
                    job_id: "job_1",
                    job_kind: "embedding",
                    phase: status === "paused" ? "paused" : "embedding_inference",
                    root_id: "root_1",
                    status,
                    asset_id: null,
                    folder_path: null,
                    scope_json: null,
                    options_json: null,
                    total_items: 10,
                    processed_items: status === "paused" ? 5 : 4,
                    success_items: status === "paused" ? 5 : 4,
                    skipped_items: 0,
                    failed_items: 0,
                    progress_json: null,
                    retry_of_job_id: null,
                    attempt_index: 1,
                    retry_policy_json: null,
                    error_code: null,
                    error_message: null,
                    failure_category: null,
                    severity: null,
                    retryable: 0,
                    requires_user_action: 0,
                    report_path: null,
                    result_path: null,
                    created_at: "2026-01-01 00:00:00",
                    queued_at: "2026-01-01 00:00:00",
                    started_at: "2026-01-01 00:00:00",
                    paused_at: status === "paused" ? "2026-01-01 00:00:05" : null,
                    finished_at: null,
                    last_heartbeat_at: "2026-01-01 00:00:05",
                  },
                ]
              : [];
            this.dispatch("jobs", new MessageEvent("jobs", { data: JSON.stringify(jobs) }));
            jobEventState.delivered += 1;
          };
          window.setTimeout(() => {
            if (jobEventState.delivered > 0) return;
            dispatchJobs("running");
            if (nativeOptions.multiJobEvents) {
              window.setTimeout(() => dispatchJobs("paused"), 40);
            }
          }, 20);
        }

        addEventListener(type: string, listener: JobListener) {
          this.listeners[type] = [...(this.listeners[type] || []), listener];
        }

        removeEventListener(type: string, listener: JobListener) {
          this.listeners[type] = (this.listeners[type] || []).filter((item) => item !== listener);
        }

        close() {
          this.readyState = 2;
        }

        private dispatch(type: string, event: MessageEvent) {
          for (const listener of this.listeners[type] || []) listener(event);
        }
      }

      Object.defineProperty(window, "EventSource", { value: MockEventSource, configurable: true });
      if (!nativeOptions.desktop) return;

      const nativeCalls: NativeCall[] = [];
      const nativeStatus: {
        playing: boolean;
        time_pos_ms: number;
        lut_enabled: boolean;
        lut_available: boolean;
        lut_name: string;
        lut_path_status: string;
        filter_path: string;
        error: string | null;
        [key: string]: unknown;
      } = {
        available: true,
        playing: false,
        asset_id: "vid_1",
        time_pos_ms: 5000,
        duration_ms: 60000,
        codec: "h264",
        resolution: "1920x1080",
        bit_depth: "8-bit",
        chroma_format: "yuv420p",
        decode_path: "hardware",
        renderer: "GPU",
        dropped_frames: 0,
        hwdec: "auto-safe",
        volume: 100,
        muted: false,
        lut_enabled: true,
        lut_available: true,
        lut_name: "Mock LUT",
        lut_path_status: "native_gpu",
        filter_path: "mpv-native-lut",
        error: null,
      };
      Object.defineProperty(window, "__nativeCalls", { value: nativeCalls, configurable: true });
      Object.defineProperty(window, "__TAURI_INTERNALS__", {
        value: {
          transformCallback: () => 1,
          unregisterCallback: () => undefined,
          convertFileSrc: (value: string) => value,
          invoke: async (cmd: string, args?: Record<string, unknown>) => {
            nativeCalls.push({ cmd, args });
            if (cmd === "start_services") {
              return {
                backend_ready: true,
                qdrant_ready: true,
                backend_port: 8001,
                qdrant_port: 6333,
                api_url: "http://127.0.0.1:8001",
                log_dir: "",
                backend_log: "",
                qdrant_log: "",
              };
            }
            if (cmd === "pick_directory") return "C:\\Mock\\Picked";
            if (cmd === "pick_directories") return ["C:\\Mock\\Picked", "C:\\Mock\\Picked2"];
            if (cmd === "reveal_asset_in_explorer" || cmd === "open_folder_in_explorer") return undefined;
            if (cmd === "native_player_play") nativeStatus.playing = true;
            if (cmd === "native_player_pause") nativeStatus.playing = false;
            if (cmd === "native_player_seek" && typeof args?.ms === "number") nativeStatus.time_pos_ms = args.ms;
            if (cmd === "native_player_set_lut" && typeof args?.enabled === "boolean") {
              if (nativeOptions.nativeLutFailure && args.enabled) {
                nativeStatus.lut_enabled = false;
                nativeStatus.lut_available = false;
                nativeStatus.lut_name = "";
                nativeStatus.lut_path_status = "unavailable";
                nativeStatus.filter_path = "none";
                nativeStatus.error = "No matching local LUT for this video";
              } else {
                nativeStatus.lut_enabled = args.enabled;
                nativeStatus.lut_path_status = args.enabled ? "native_gpu" : "available";
                nativeStatus.filter_path = args.enabled ? "mpv-native-lut" : "none";
                nativeStatus.error = null;
              }
            }
            return { ...nativeStatus };
          },
        },
        configurable: true,
      });
      Object.defineProperty(window, "__TAURI__", { value: {}, configurable: true });
    },
    {
      desktop: Boolean(options.desktop),
      nativeLutFailure: Boolean(options.nativeLutFailure),
      withJob: Boolean(options.withJob),
      multiJobEvents: Boolean(options.multiJobEvents),
    },
  );
}
