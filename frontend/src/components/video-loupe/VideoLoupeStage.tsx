import type { RefObject } from "react";

type VideoLoupeStageProps = {
  isDesktop: boolean;
  hostRef: RefObject<HTMLDivElement | null>;
  nativeError: string;
  unsupported: boolean;
  videoSrc: string;
  onUnsupported: () => void;
};

export function VideoLoupeStage({ isDesktop, hostRef, nativeError, unsupported, videoSrc, onUnsupported }: VideoLoupeStageProps) {
  return (
    <main className="video-loupe-stage">
      {isDesktop ? (
        <div ref={hostRef} className="native-player-host">
          {nativeError && <div className="unsupported-codec">{nativeError}</div>}
        </div>
      ) : unsupported ? (
        <div className="unsupported-codec">当前编码不支持浏览器原片播放。ArchiveSystem 不会为播放生成持久代理文件。</div>
      ) : (
        <video controls src={videoSrc} onError={onUnsupported} />
      )}
    </main>
  );
}
