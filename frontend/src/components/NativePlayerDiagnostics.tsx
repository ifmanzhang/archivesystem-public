import type { NativePlayerStatus } from "../runtime";

export function NativePlayerDiagnostics({ status, error }: { status: NativePlayerStatus | null; error: string }) {
  return (
    <aside className="native-player-diagnostics">
      <strong>播放诊断</strong>
      <span>codec: {status?.codec || "unknown"}</span>
      <span>resolution: {status?.resolution || "unknown"}</span>
      <span>bit depth: {status?.bit_depth || "unknown"}</span>
      <span>chroma: {status?.chroma_format || "unknown"}</span>
      <span>decode: {status?.decode_path || "unknown"}</span>
      <span>renderer: {status?.renderer || "unknown"}</span>
      <span>lut path: {status?.lut_path_status || "unknown"}</span>
      <span>filter: {status?.filter_path || "unknown"}</span>
      <span>dropped: {status?.dropped_frames ?? "unknown"}</span>
      {error && <span className="diagnostic-error">{error}</span>}
    </aside>
  );
}
