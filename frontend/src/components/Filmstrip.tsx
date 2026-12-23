import type React from "react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Asset } from "../types";
import { assetItemKey } from "../utils/gallery";
import { ThumbnailPreview } from "./ThumbnailPreview";

export function Filmstrip({
  assets,
  selectedId,
  thumbnailReloadToken,
  onSelect,
  onOpen,
  onOpenInExplorer,
}: {
  assets: Asset[];
  selectedId?: string;
  thumbnailReloadToken: number;
  onSelect: (asset: Asset) => void;
  onOpen: (asset: Asset) => void;
  onOpenInExplorer: (event: React.MouseEvent, asset: Asset) => void;
}) {
  const previewAssets = useMemo(() => assets.filter((asset) => asset.media_type === "image" || asset.media_type === "video"), [assets]);
  const stripRef = useRef<HTMLElement | null>(null);
  const [viewport, setViewport] = useState({ width: 0, scrollLeft: 0, itemWidth: 96 });
  const itemGap = 1;
  const itemPitch = viewport.itemWidth + itemGap;
  const selectedIndex = useMemo(
    () => (selectedId ? previewAssets.findIndex((asset) => assetItemKey(asset) === selectedId) : -1),
    [previewAssets, selectedId],
  );

  useEffect(() => {
    const strip = stripRef.current;
    if (!strip) return;
    const update = () =>
      setViewport((current) => ({
        ...current,
        width: strip.clientWidth,
        scrollLeft: strip.scrollLeft,
        itemWidth: measureFilmstripItemWidth(strip),
      }));
    update();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(update);
    observer?.observe(strip);
    window.addEventListener("resize", update);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", update);
    };
  }, []);

  useEffect(() => {
    const strip = stripRef.current;
    if (!strip || selectedIndex < 0) return;
    const itemLeft = selectedIndex * itemPitch;
    const itemRight = itemLeft + viewport.itemWidth;
    const visibleLeft = strip.scrollLeft;
    const visibleRight = visibleLeft + strip.clientWidth;
    let nextScrollLeft = visibleLeft;
    if (itemLeft < visibleLeft) {
      nextScrollLeft = itemLeft;
    } else if (itemRight > visibleRight) {
      nextScrollLeft = Math.max(0, itemRight - strip.clientWidth);
    }
    if (Math.abs(nextScrollLeft - visibleLeft) < 1) return;
    strip.scrollLeft = nextScrollLeft;
    setViewport((current) => ({ ...current, scrollLeft: nextScrollLeft }));
  }, [itemPitch, selectedIndex, viewport.itemWidth, viewport.width]);

  function handleWheel(event: React.WheelEvent<HTMLElement>) {
    const strip = stripRef.current;
    if (!strip) return;
    if (Math.abs(event.deltaY) <= Math.abs(event.deltaX)) return;
    event.preventDefault();
    strip.scrollLeft += event.deltaY;
  }

  const overscanItems = 6;
  const startIndex = Math.max(0, Math.floor(viewport.scrollLeft / itemPitch) - overscanItems);
  const visibleItems = viewport.width > 0 ? Math.ceil(viewport.width / itemPitch) + overscanItems * 2 : overscanItems * 2 + 1;
  const endIndex = Math.min(previewAssets.length, startIndex + visibleItems);
  const visibleAssets = previewAssets.slice(startIndex, endIndex);
  const paddingLeft = startIndex * itemPitch;
  const paddingRight = Math.max(0, (previewAssets.length - endIndex) * itemPitch);

  return (
    <footer
      className="filmstrip"
      ref={stripRef}
      onWheel={handleWheel}
      onScroll={(event) => {
        const strip = event.currentTarget;
        setViewport((current) => ({ ...current, width: strip.clientWidth, scrollLeft: strip.scrollLeft }));
      }}
    >
      {paddingLeft > 0 && <span className="filmstrip-spacer" style={{ flexBasis: `${paddingLeft}px` }} aria-hidden="true" />}
      {visibleAssets.map((asset) => (
        <button
          key={assetItemKey(asset)}
          className={assetItemKey(asset) === selectedId ? "film-thumb selected" : "film-thumb"}
          title={asset.relative_path}
          onClick={() => onSelect(asset)}
          onDoubleClick={() => onOpen(asset)}
          onContextMenu={(event) => onOpenInExplorer(event, asset)}
        >
          <ThumbnailPreview asset={asset} reloadToken={thumbnailReloadToken} />
        </button>
      ))}
      {paddingRight > 0 && <span className="filmstrip-spacer" style={{ flexBasis: `${paddingRight}px` }} aria-hidden="true" />}
      {!previewAssets.length && <span className="empty-copy">没有可预览的素材</span>}
    </footer>
  );
}

function measureFilmstripItemWidth(strip: HTMLElement) {
  const renderedThumb = strip.querySelector<HTMLElement>(".film-thumb");
  const renderedWidth = renderedThumb?.getBoundingClientRect().width ?? 0;
  if (Number.isFinite(renderedWidth) && renderedWidth > 0) return renderedWidth;
  const style = window.getComputedStyle(strip);
  const configuredHeight = parsePixels(style.getPropertyValue("--filmstrip-height"));
  if (configuredHeight > 0) return Math.max(48, (configuredHeight - 16) * (4 / 3));
  const verticalPadding = parsePixels(style.paddingTop) + parsePixels(style.paddingBottom);
  const verticalBorder = parsePixels(style.borderTopWidth) + parsePixels(style.borderBottomWidth);
  const contentHeight = strip.clientHeight - verticalPadding - verticalBorder;
  if (!Number.isFinite(contentHeight) || contentHeight <= 0) return 96;
  return Math.max(48, contentHeight * (4 / 3));
}

function parsePixels(value: string) {
  const parsed = Number.parseFloat(value);
  return Number.isFinite(parsed) ? parsed : 0;
}
