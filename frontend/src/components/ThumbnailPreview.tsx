import { useEffect, useRef, useState } from "react";
import { Image as ImageIcon } from "lucide-react";
import { mediaUrlsApi } from "../api";
import type { Asset } from "../types";
import { RawPlaceholder, VideoPlaceholder } from "./MediaPlaceholders";

const DIRECT_PREVIEW_FORMATS = new Set(["jpg", "jpeg", "png", "webp", "gif", "avif", "bmp"]);

export function ThumbnailPreview({
  asset,
  large = false,
  preferAdjustedPreview = false,
  reloadToken = 0,
}: {
  asset: Asset;
  large?: boolean;
  preferAdjustedPreview?: boolean;
  reloadToken?: number;
}) {
  const [failed, setFailed] = useState(false);
  const [retryToken, setRetryToken] = useState(0);
  const [displaySrc, setDisplaySrc] = useState("");
  const [sourceKind, setSourceKind] = useState<"adjusted" | "thumbnail" | "preview">(
    preferAdjustedPreview && asset.media_type === "image" ? "adjusted" : "thumbnail",
  );
  const retryTimer = useRef<number | null>(null);
  const loadToken = useRef(0);
  const thumbnailVersion = encodeURIComponent(
    `${asset.updated_at || asset.mtime_ns}-${asset.thumbnail_status || "unknown"}-${reloadToken}-${retryToken}`,
  );
  const directPreviewSupported = DIRECT_PREVIEW_FORMATS.has((asset.file_format || "").toLowerCase());
  const targetSrc =
    asset.media_type === "video"
      ? mediaUrlsApi.videoKeyframeUrl(asset.asset_id, asset.segment_id, thumbnailVersion)
      : sourceKind === "adjusted"
        ? `${mediaUrlsApi.adjustedPreviewUrl(asset.asset_id)}?v=${thumbnailVersion}`
        : sourceKind === "thumbnail"
          ? `${mediaUrlsApi.thumbnailUrl(asset.asset_id)}?v=${thumbnailVersion}`
          : `${mediaUrlsApi.previewUrl(asset.asset_id)}?v=${thumbnailVersion}`;

  useEffect(() => {
    if (retryTimer.current !== null) {
      window.clearTimeout(retryTimer.current);
      retryTimer.current = null;
    }
    setFailed(false);
    setRetryToken(0);
    setDisplaySrc("");
    setSourceKind(preferAdjustedPreview && asset.media_type === "image" ? "adjusted" : "thumbnail");
    return () => {
      if (retryTimer.current !== null) {
        window.clearTimeout(retryTimer.current);
        retryTimer.current = null;
      }
    };
  }, [asset.asset_id, asset.media_type, preferAdjustedPreview]);

  useEffect(() => {
    if (!["image", "video"].includes(asset.media_type)) return;
    const token = ++loadToken.current;
    const image = new window.Image();
    image.decoding = "async";
    image.onload = () => {
      if (loadToken.current !== token) return;
      setDisplaySrc(targetSrc);
      setFailed(false);
    };
    image.onerror = () => {
      if (loadToken.current !== token) return;
      retryThumbnailLoad();
    };
    image.src = targetSrc;
    return () => {
      image.onload = null;
      image.onerror = null;
    };
  }, [asset.media_type, targetSrc]);

  function retryThumbnailLoad() {
    if (sourceKind === "adjusted") {
      setSourceKind("thumbnail");
      setFailed(false);
      return;
    }
    if (sourceKind === "thumbnail" && directPreviewSupported) {
      setSourceKind("preview");
      setFailed(false);
      return;
    }
    if (!displaySrc) setFailed(true);
    if (retryTimer.current !== null) return;
    retryTimer.current = window.setTimeout(() => {
      retryTimer.current = null;
      if (!displaySrc) setFailed(false);
      setRetryToken(Date.now());
    }, 1800);
  }

  if (!["image", "video"].includes(asset.media_type)) {
    return <ImageIcon size={large ? 40 : 30} />;
  }
  if (failed) {
    if (asset.media_type === "video") return <VideoPlaceholder format={asset.file_format} large={large} />;
    return <RawPlaceholder format={asset.file_format} large={large} />;
  }
  if (!displaySrc) {
    if (asset.media_type === "video") return <VideoPlaceholder format={asset.file_format} large={large} />;
    return <RawPlaceholder format={asset.file_format} large={large} />;
  }
  return (
    <img
      loading="lazy"
      className={large ? "detail-thumb" : undefined}
      src={displaySrc}
      alt=""
      onLoad={() => setFailed(false)}
      onError={() => {
        setDisplaySrc("");
        retryThumbnailLoad();
      }}
    />
  );
}
