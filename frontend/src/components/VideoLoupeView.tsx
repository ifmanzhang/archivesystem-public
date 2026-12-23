import { runtime } from "../runtime";
import type { Asset } from "../types";
import { NativePlayerDiagnostics } from "./NativePlayerDiagnostics";
import { VideoLoupeControls } from "./video-loupe/VideoLoupeControls";
import { VideoLoupeHeader } from "./video-loupe/VideoLoupeHeader";
import { VideoLoupeLutBar } from "./video-loupe/VideoLoupeLutBar";
import { VideoLoupeStage } from "./video-loupe/VideoLoupeStage";
import { useVideoLutSelection } from "./video-loupe/useVideoLutSelection";
import { useVideoNativePlayer } from "./video-loupe/useVideoNativePlayer";

export function VideoLoupeView({ asset, onClose }: { asset: Asset; onClose: () => void }) {
  const player = useVideoNativePlayer(asset);
  const lut = useVideoLutSelection({
    asset,
    nativeStatus: player.nativeStatus,
    setNativeError: player.setNativeError,
    setNativeStatusFromAction: player.setNativeStatusFromAction,
    setLutPreview: player.setLutPreview,
    reloadPlayer: player.reloadPlayer,
  });
  const isDesktop = runtime.isDesktop();

  return (
    <div className="video-loupe">
      <VideoLoupeHeader asset={asset} onClose={onClose} />
      <VideoLoupeLutBar
        isDesktop={isDesktop}
        lutPreview={player.lutPreview}
        onTogglePreview={(enabled) => void player.toggleNativeLut(enabled)}
        selectedLutFile={lut.selectedLutFile}
        onSelectLutFile={lut.setSelectedLutFile}
        videoLutStatus={lut.videoLutStatus}
        nativeStatus={player.nativeStatus}
        lutSaveStatus={lut.lutSaveStatus}
        onSave={() => void lut.saveLoupeLut()}
      />
      <VideoLoupeStage
        isDesktop={isDesktop}
        hostRef={player.hostRef}
        nativeError={player.nativeError}
        unsupported={player.unsupported}
        videoSrc={player.videoSrc}
        onUnsupported={() => player.setUnsupported(true)}
      />
      {isDesktop && (
        <VideoLoupeControls
          nativeStatus={player.nativeStatus}
          reversePlaying={player.reversePlaying}
          timeline={player.timeline}
          isSeeking={player.isSeeking}
          setIsSeeking={player.setIsSeeking}
          setSeekDraftMs={player.setSeekDraftMs}
          selectedLutFile={lut.selectedLutFile}
          autoLutLabel={lut.autoLutLabel}
          sortedVideoLuts={lut.sortedVideoLuts}
          onSelectInlineLut={lut.applyLoupeLutChoice}
          togglePlayback={player.togglePlayback}
          pausePlayback={player.pausePlayback}
          startReversePlayback={player.startReversePlayback}
          seekTo={player.seekTo}
          jumpBy={player.jumpBy}
          toggleMuted={player.toggleMuted}
          setVolume={player.setVolume}
        />
      )}
      <NativePlayerDiagnostics status={player.nativeStatus} error={player.nativeError} />
    </div>
  );
}
