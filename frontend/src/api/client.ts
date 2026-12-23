import type { LibraryRoot } from "../types";
import { runtime } from "../runtime";

export const API_BASE = runtime.apiBaseUrl();
export const API_DISPLAY_BASE = API_BASE || "http://127.0.0.1:8001";

export function sanitizeRoot<T extends LibraryRoot>(root: T): T {
  return { ...root, root_path: "", sidecar_path: "" };
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
    });
  } catch {
    if (runtime.isDesktop()) {
      try {
        await runtime.startServices();
        response = await fetch(`${API_BASE}${path}`, {
          ...options,
          headers: {
            "Content-Type": "application/json",
            ...(options.headers || {}),
          },
        });
      } catch {
        throw new Error(`无法连接 ${API_DISPLAY_BASE}${path}。已尝试启动 ArchiveSystem API，请稍后重试。`);
      }
    } else {
      throw new Error(`无法连接 ${API_DISPLAY_BASE}${path}。请确认 ArchiveSystem API 正在 127.0.0.1:8001 运行。`);
    }
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: response.statusText }));
    throw new Error(body.detail || response.statusText);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return response.json() as Promise<T>;
}

export function queryString(params: Record<string, unknown>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (Array.isArray(value)) {
      if (value.length) query.set(key, value.join(","));
    } else if (value) {
      query.set(key, String(value));
    }
  }
  const value = query.toString();
  return value ? `?${value}` : "";
}
