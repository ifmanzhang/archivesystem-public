import { ChevronLeft, ChevronRight, Pause, Play, Volume2, VolumeX } from "lucide-react";
import type { Dispatch, SetStateAction } from "react";
import type { NativePlayerStatus } from "../../runtime";
import { formatTimecode } from "../../utils/formatting";
import { VideoLoupeTimeline } from "./VideoLoupeTimeline";
import type { VideoLutOption } from "./useVideoLutSelection";
import type { VideoLoupeTimeline as VideoLoupeTimelineState } from "./useVideoNativePlayer";

type VideoLoupeControlsProps = {
  nativeStatus: NativePlayerStatus | null;
  reversePlaying: boolean;
  timeline: VideoLoupeTimelineState;
  isSeeking: boolean;
  setIsSeeking: Dispatch<SetStateAction<boolean>>;
  setSeekDraftMs: Dispatch<SetStateAction<number>>;
  selectedLutFile: string;
  autoLutLabel: string;
  sortedVideoLuts: VideoLutOption[];
  onSelectInlineLut: (value: string) => Promise<void>;
  togglePlayback: () => Promise<void>;
  pausePlayback: () => Promise<void>;
  startReversePlayback: () => Promise<void>;
  seekTo: (ms: number) => Promise<void>;
  jumpBy: (deltaMs: number) => Promise<void>;
  toggleMuted: () => Promise<void>;
  setVolume: (value: number) => Promise<void>;
};

export function VideoLoupeControls({
  nativeStatus,
  reversePlaying,
  timeline,
  isSeeking,
  setIsSeeking,
  setSeekDraftMs,
  selectedLutFile,
  autoLutLabel,
  sortedVideoLuts,
  onSelectInlineLut,
  togglePlayback,
  pausePlayback,
  startReversePlayback,
  seekTo,
  jumpBy,
  toggleMuted,
  setVolume,
}: VideoLoupeControlsProps) {
  return (
    <div className="video-loupe-controls">
      <VideoLoupeTimeline
        timeline={timeline}
        isSeeking={isSeeking}
        setIsSeeking={setIsSeeking}
        setSeekDraftMs={setSeekDraftMs}
        seekTo={seekTo}
      />
      <div className="video-command-row">
        <label className="video-lut-inline">
          <span>LUT</span>
          <select value={selectedLutFile} onChange={(event) => void onSelectInlineLut(event.target.value)}>
            <option value="">{autoLutLabel}</option>
            <option value="__none__">无 LUT 应用（直出）</option>
            {sortedVideoLuts.map((lut) => (
              <option key={lut.file} value={lut.file}>
                {lut.vendor ? `${lut.vendor} / ${lut.name}` : lut.name}
              </option>
            ))}
          </select>
        </label>
        <div className="video-transport-controls primary">
          <button className={reversePlaying ? "active" : ""} title="倒放" onClick={() => void startReversePlayback()}>
            <Play className="reverse-play-icon" size={18} />
          </button>
          <button title="播放" onClick={() => void togglePlayback()}>
            <Play size={20} />
          </button>
          <button title="暂停" onClick={() => void pausePlayback()}>
            <Pause size={20} />
          </button>
        </div>
        <div className="video-transport-controls">
          <button title="后退 5 秒" onClick={() => void jumpBy(-5000)}>
            <ChevronLeft size={16} />
          </button>
          <button title={nativeStatus?.playing ? "暂停" : "播放"} onClick={() => void togglePlayback()}>
            {nativeStatus?.playing ? <Pause size={16} /> : <Play size={16} />}
          </button>
          <button title="前进 5 秒" onClick={() => void jumpBy(5000)}>
            <ChevronRight size={16} />
          </button>
        </div>
        <span className="video-range-summary">
          {timeline.hasPlaybackRange ? `IN ${formatTimecode(timeline.inPointMs)} / OUT ${formatTimecode(timeline.outPointMs)}` : "完整视频"}
        </span>
        <div className="video-audio-controls">
          <button title={nativeStatus?.muted ? "取消静音" : "静音"} onClick={() => void toggleMuted()}>
            {nativeStatus?.muted ? <VolumeX size={16} /> : <Volume2 size={16} />}
          </button>
          <label className="video-volume-control" title="音量">
            <span>{Math.round(nativeStatus?.muted ? 0 : (nativeStatus?.volume ?? 100))}%</span>
            <input
              type="range"
              min={0}
              max={100}
              step={1}
              value={Math.round(nativeStatus?.volume ?? 100)}
              onChange={(event) => void setVolume(Number(event.target.value))}
            />
          </label>
        </div>
      </div>
    </div>
  );
}
