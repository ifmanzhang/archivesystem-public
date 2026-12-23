import { useCallback, useEffect, useState } from "react";
import { systemApi } from "../api";
import { runtime } from "../runtime";
import type { Status } from "../types";

const STARTUP_STATUS_TIMEOUT_MS = 45_000;

function delay(ms: number) {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

async function waitForStatus(timeoutMs = STARTUP_STATUS_TIMEOUT_MS) {
  const started = Date.now();
  let lastError: unknown = null;
  while (Date.now() - started < timeoutMs) {
    try {
      return await systemApi.status();
    } catch (err) {
      lastError = err;
      await delay(700);
    }
  }
  throw lastError instanceof Error ? lastError : new Error("本地后端启动超时");
}

export function useAppStartup() {
  const [status, setStatus] = useState<Status | null>(null);
  const [startupMessage, setStartupMessage] = useState("正在启动本地服务...");
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    async function boot() {
      try {
        if (runtime.isDesktop()) {
          setStartupMessage("正在启动 Qdrant 和本地后端...");
          await runtime.startServices();
        }
        const nextStatus = runtime.isDesktop() ? await waitForStatus() : await systemApi.status();
        if (!cancelled) setStatus(nextStatus);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "启动失败");
          setStartupMessage("本地服务启动失败");
        }
      }
    }
    boot();
    return () => {
      cancelled = true;
    };
  }, []);

  const refreshStatus = useCallback(async () => {
    const nextStatus = await systemApi.status();
    setStatus(nextStatus);
    return nextStatus;
  }, []);

  return { status, setStatus, startupMessage, error, setError, refreshStatus };
}
