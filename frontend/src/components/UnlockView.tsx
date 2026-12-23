import { useState } from "react";
import { KeyRound, ShieldCheck } from "lucide-react";
import { systemApi } from "../api";

export function UnlockView({
  onUnlocked,
  error,
  setError,
}: {
  onUnlocked: () => void;
  error: string;
  setError: (value: string) => void;
}) {
  const [busy, setBusy] = useState(false);

  async function unlock() {
    setBusy(true);
    setError("");
    try {
      await systemApi.unlock();
      onUnlocked();
    } catch (err) {
      setError(err instanceof Error ? err.message : "打开库失败");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="unlock-screen">
      <section className="unlock-panel">
        <div className="brand-mark">
          <ShieldCheck size={30} />
          <div>
            <h1>ArchiveSystem</h1>
            <p>本地素材库</p>
          </div>
        </div>
        <p className="muted">数据库不加密，打开后即可编目和检索。所有服务仅监听 127.0.0.1。</p>
        <button className="primary" onClick={unlock} disabled={busy} autoFocus>
          <KeyRound size={17} />
          打开素材库
        </button>
        {error && <div className="error-banner">{error}</div>}
      </section>
    </main>
  );
}
