import { useEffect, useState } from "react";
import { FolderOpen, X } from "lucide-react";
import { systemApi } from "../api";
import type { DirectoryListing } from "../types";

export function DirectoryPicker({ onCancel, onChoose }: { onCancel: () => void; onChoose: (path: string) => void }) {
  const [listing, setListing] = useState<DirectoryListing | null>(null);
  const [error, setError] = useState("");

  async function load(path?: string | null) {
    setError("");
    try {
      setListing(await systemApi.directories(path));
    } catch (err) {
      setError(err instanceof Error ? err.message : "读取目录失败");
    }
  }

  useEffect(() => {
    load();
  }, []);

  return (
    <div className="modal-backdrop">
      <section className="modal">
        <div className="dialog-header">
          <h2>选择 Windows 文件夹</h2>
          <button onClick={onCancel}>
            <X size={16} />
          </button>
        </div>
        <p className="muted">原生选择器不可用时，可在这里浏览目录并选择。</p>
        {error && <div className="error-banner">{error}</div>}
        <div className="path-bar">
          <code>{listing?.path || "此电脑"}</code>
          <button onClick={() => listing?.path && onChoose(listing.path)} disabled={!listing?.path}>
            选择当前目录
          </button>
        </div>
        <div className="directory-list">
          {listing?.parent && (
            <button className="directory-choice" onClick={() => load(listing.parent)}>
              ..
            </button>
          )}
          {listing?.directories.map((directory) => (
            <button className="directory-choice" key={directory.path} onClick={() => load(directory.path)}>
              <FolderOpen size={16} />
              {directory.name}
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
