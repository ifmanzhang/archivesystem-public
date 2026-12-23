import type { Dispatch, SetStateAction } from "react";
import { formatTimecode } from "../../utils/formatting";
import type { VideoLoupeTimeline as VideoLoupeTimelineState } from "./useVideoNativePlayer";

type VideoLoupeTimelineProps = {
  timeline: VideoLoupeTimelineState;
  isSeeking: boolean;
  setIsSeeking: Dispatch<SetStateAction<boolean>>;
  setSeekDraftMs: Dispatch<SetStateAction<number>>;
  seekTo: (ms: number) => Promise<void>;
};

export function VideoLoupeTimeline({ timeline, isSeeking, setIsSeeking, setSeekDraftMs, seekTo }: VideoLoupeTimelineProps) {
  return (
    <div className="video-timeline-row">
      <span className="video-timecode current">{formatTimecode(timeline.currentMs)}</span>
      <div className="video-timeline-track">
        {timeline.hasPlaybackRange && <div className="video-range-mask before" style={{ width: `${timeline.inPointPercent}%` }} />}
        {timeline.hasPlaybackRange && timeline.outPointMs !== null && (
          <div className="video-range-mask after" style={{ left: `${timeline.outPointPercent}%`, width: `${100 - timeline.outPointPercent}%` }} />
        )}
        {timeline.hasPlaybackRange && (
          <span className="video-range-marker in" style={{ left: `${timeline.inPointPercent}%` }} title={`IN ${formatTimecode(timeline.inPointMs)}`} />
        )}
        {timeline.hasPlaybackRange && timeline.outPointMs !== null && (
          <span className="video-range-marker out" style={{ left: `${timeline.outPointPercent}%` }} title={`OUT ${formatTimecode(timeline.outPointMs)}`} />
        )}
        <div className="video-track-base">
          <span className="video-track-played" style={{ width: `${timeline.currentPercent}%` }} />
        </div>
        <span className="video-track-thumb" style={{ left: `${timeline.currentPercent}%` }} />
        <input
          className="video-seek-slider"
          type="range"
          min={0}
          max={timeline.timelineEndMs || 1}
          step={100}
          value={timeline.timelineEndMs ? timeline.currentMs : 0}
          disabled={!timeline.timelineEndMs}
          onPointerDown={() => setIsSeeking(true)}
          onChange={(event) => {
            setSeekDraftMs(Number(event.target.value));
          }}
          onPointerUp={(event) => {
            setIsSeeking(false);
            void seekTo(Number((event.currentTarget as HTMLInputElement).value));
          }}
          onKeyUp={(event) => {
            if (event.key === "Enter" || event.key === " ") {
              void seekTo(Number((event.currentTarget as HTMLInputElement).value));
            }
          }}
          onBlur={(event) => {
            if (isSeeking) {
              setIsSeeking(false);
              void seekTo(Number(event.currentTarget.value));
            }
          }}
        />
      </div>
      <span className="video-timecode duration">{formatTimecode(timeline.timelineEndMs || null)}</span>
    </div>
  );
}
