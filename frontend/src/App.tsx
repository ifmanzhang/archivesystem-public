import { useEffect } from "react";
import { BootView } from "./components/BootView";
import { UnlockView } from "./components/UnlockView";
import { useAppStartup } from "./hooks/useAppStartup";
import { WorkspaceShell } from "./workspace/WorkspaceShell";

const LOCKED_LIBRARY_MESSAGE = "本地编目库尚未打开";

export function App() {
  const { status, startupMessage, error, setError, refreshStatus } = useAppStartup();

  useEffect(() => {
    if (!status?.unlocked || error !== LOCKED_LIBRARY_MESSAGE) return;
    void refreshStatus()
      .then((nextStatus) => {
        if (nextStatus.unlocked) setError("");
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "刷新库状态失败");
      });
  }, [error, refreshStatus, setError, status?.unlocked]);

  if (!status) {
    return <BootView message={startupMessage} error={error} />;
  }

  if (!status.unlocked) {
    return <UnlockView onUnlocked={refreshStatus} error={error} setError={setError} />;
  }

  return <WorkspaceShell status={status} error={error} setError={setError} />;
}
