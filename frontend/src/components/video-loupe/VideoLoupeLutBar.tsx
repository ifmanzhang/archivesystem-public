import type { NativePlayerStatus } from "../../runtime";
import type { VideoLutStatus } from "../../types";

type VideoLoupeLutBarProps = {
  isDesktop: boolean;
  lutPreview: boolean;
  onTogglePreview: (enabled: boolean) => void;
  selectedLutFile: string;
  onSelectLutFile: (value: string) => void;
  videoLutStatus: VideoLutStatus | null;
  nativeStatus: NativePlayerStatus | null;
  lutSaveStatus: string;
  onSave: () => void;
};

export function VideoLoupeLutBar({
  isDesktop,
  lutPreview,
  onTogglePreview,
  selectedLutFile,
  onSelectLutFile,
  videoLutStatus,
  nativeStatus,
  lutSaveStatus,
  onSave,
}: VideoLoupeLutBarProps) {
  return (
    <div className="video-loupe-options">
      <label>
        <input type="checkbox" checked={lutPreview} onChange={(event) => onTogglePreview(event.target.checked)} />
        LUT 实时预览
      </label>
      <label className="video-lut-picker">
        <span>手动 LUT</span>
        <select value={selectedLutFile} onChange={(event) => onSelectLutFile(event.target.value)}>
          <option value="">自动匹配 / 不强制</option>
          {(videoLutStatus?.luts || []).map((lut) => (
            <option key={lut.file} value={lut.file}>
              {lut.vendor ? `${lut.vendor} / ${lut.name}` : lut.name}
            </option>
          ))}
        </select>
      </label>
      <button className="compact-action" onClick={onSave}>
        应用 LUT
      </button>
      {isDesktop ? (
        <span>
          {nativeStatus?.hwdec ? `hwdec ${nativeStatus.hwdec}` : "native mpv"}
          {" / "}
          {nativeStatus?.lut_available ? `LUT ${nativeStatus.lut_name || "matched"}` : "未匹配 LUT"}
        </span>
      ) : (
        <span>Web fallback</span>
      )}
      {lutSaveStatus && <span className="lut-save-status">{lutSaveStatus}</span>}
    </div>
  );
}
