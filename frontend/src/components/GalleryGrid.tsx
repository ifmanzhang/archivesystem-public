import { useEffect, useRef, useState } from "react";
import { Image as ImageIcon } from "lucide-react";
import type { Asset } from "../types";
import { formatBytes, formatTimecode } from "../utils/formatting";
import { assetItemKey, assetTitle, videoSegmentBadge } from "../utils/gallery";
import { ThumbnailPreview } from "./ThumbnailPreview";

const GRID_ROW_GAP = 1;
const GRID_META_HEIGHT = 48;

export function GridView({
  assets,
  totalAssets,
  selectedId,
  columnsPerRow,
  preferAdjustedPreview = false,
  thumbnailReloadToken,
  onSelect,
  onOpen,
  onSimilar,
  showSimilar = true,
  onNearEnd,
  onOpenInExplorer,
}: {
  assets: Asset[];
  totalAssets: number;
  selectedId?: string;
  columnsPerRow: number;
  preferAdjustedPreview?: boolean;
  thumbnailReloadToken: number;
  onSelect: (asset: Asset) => void;
  onOpen: (asset: Asset) => void;
  onSimilar: (asset: Asset) => void;
  showSimilar?: boolean;
  onNearEnd?: () => void;
  onOpenInExplorer: (event: React.MouseEvent, asset: Asset) => void;
}) {
  const columns = Math.max(1, Math.min(columnsPerRow, assets.length || columnsPerRow));
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const [viewport, setViewport] = useState({ width: 0, height: 0, scrollTop: 0 });
  const tileWidth = viewport.width > 0 ? Math.max(1, (viewport.width - Math.max(0, columns - 1) * GRID_ROW_GAP) / columns) : 160;
  const rowHeight = Math.ceil(tileWidth * 0.75 + GRID_META_HEIGHT);
  const rowCount = Math.ceil(assets.length / columns);
  const totalGridHeight = Math.max(rowHeight, rowCount * rowHeight + Math.max(0, rowCount - 1) * GRID_ROW_GAP);
  const rowStride = rowHeight + GRID_ROW_GAP;

  useEffect(() => {
    const element = viewportRef.current;
    if (!element) return;
    const update = () =>
      setViewport((current) => ({
        ...current,
        width: element.clientWidth,
        height: element.clientHeight,
        scrollTop: element.scrollTop,
      }));
    update();
    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const viewportElement = viewportRef.current;
    if (!viewportElement || !selectedId) return;
    const selectedIndex = assets.findIndex((asset) => assetItemKey(asset) === selectedId);
    if (selectedIndex < 0) return;
    const selectedRow = Math.floor(selectedIndex / columns);
    const rowTop = selectedRow * (rowHeight + GRID_ROW_GAP);
    const rowBottom = rowTop + rowHeight;
    const visibleTop = viewportElement.scrollTop;
    const visibleBottom = visibleTop + viewportElement.clientHeight;
    const maxScrollTop = Math.max(0, totalGridHeight - viewportElement.clientHeight);
    let nextScrollTop = visibleTop;
    if (rowTop < visibleTop) {
      nextScrollTop = rowTop;
    } else if (rowBottom > visibleBottom) {
      nextScrollTop = Math.max(0, rowBottom - viewportElement.clientHeight);
    }
    nextScrollTop = Math.min(maxScrollTop, Math.max(0, nextScrollTop));
    if (Math.abs(nextScrollTop - visibleTop) < 1) return;
    viewportElement.scrollTop = nextScrollTop;
    setViewport((current) => ({ ...current, scrollTop: nextScrollTop }));
  }, [assets, columns, rowHeight, selectedId, totalGridHeight]);

  useEffect(() => {
    if (!onNearEnd || assets.length >= totalAssets || viewport.height <= 0) return;
    const nearEnd = viewport.scrollTop + viewport.height >= totalGridHeight - rowStride * 4;
    if (nearEnd) onNearEnd();
  }, [assets.length, onNearEnd, rowStride, totalAssets, totalGridHeight, viewport.height, viewport.scrollTop]);

  if (!assets.length) {
    return (
      <div className="empty-state">
        <ImageIcon size={38} />
        <span>暂无素材</span>
      </div>
    );
  }

  const overscanRows = 3;
  const startRow = Math.max(0, Math.floor(viewport.scrollTop / rowStride) - overscanRows);
  const visibleRows = viewport.height > 0 ? Math.ceil(viewport.height / rowHeight) + overscanRows * 2 : rowCount;
  const endRow = Math.min(rowCount, startRow + visibleRows);
  const startIndex = startRow * columns;
  const endIndex = Math.min(assets.length, endRow * columns);
  const visibleAssets = assets.slice(startIndex, endIndex);
  const gridTop = startRow * rowStride;

  return (
    <div
      className="asset-grid-viewport"
      ref={viewportRef}
      onScroll={(event) => {
        const element = event.currentTarget;
        setViewport((current) => ({ ...current, scrollTop: element.scrollTop }));
        if (onNearEnd && assets.length < totalAssets && element.scrollTop + element.clientHeight >= totalGridHeight - rowStride * 4) {
          onNearEnd();
        }
      }}
    >
      <div className="asset-grid-scrollarea" style={{ height: totalGridHeight }}>
        <div
          className="asset-grid"
          style={{
            gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`,
            gridAutoRows: `${rowHeight}px`,
            transform: `translateY(${gridTop}px)`,
          }}
        >
          {visibleAssets.map((asset) => (
            <AssetTileCompact
              key={assetItemKey(asset)}
              asset={asset}
              selected={assetItemKey(asset) === selectedId}
              preferAdjustedPreview={preferAdjustedPreview}
              thumbnailReloadToken={thumbnailReloadToken}
              onSelect={onSelect}
              onOpen={onOpen}
              onSimilar={onSimilar}
              showSimilar={showSimilar}
              onOpenInExplorer={onOpenInExplorer}
            />
          ))}
        </div>
      </div>
    </div>
  );
}

function AssetTileCompact({
  asset,
  selected,
  preferAdjustedPreview = false,
  thumbnailReloadToken,
  onSelect,
  onOpen,
  onSimilar,
  showSimilar = true,
  onOpenInExplorer,
}: {
  asset: Asset;
  selected: boolean;
  preferAdjustedPreview?: boolean;
  thumbnailReloadToken: number;
  onSelect: (asset: Asset) => void;
  onOpen: (asset: Asset) => void;
  onSimilar: (asset: Asset) => void;
  showSimilar?: boolean;
  onOpenInExplorer: (event: React.MouseEvent, asset: Asset) => void;
}) {
  void onSimilar;
  void showSimilar;
  const similarity = similarityPercent(asset.score);
  return (
    <article className={selected ? "asset-tile selected" : "asset-tile"} onContextMenu={(event) => onOpenInExplorer(event, asset)}>
      <button className="thumb-button" onClick={() => onSelect(asset)} onDoubleClick={() => onOpen(asset)} title={asset.relative_path}>
        <ThumbnailPreview asset={asset} reloadToken={thumbnailReloadToken} preferAdjustedPreview={preferAdjustedPreview} />
      </button>
      {videoSegmentBadge(asset) && <span className="segment-badge">{videoSegmentBadge(asset)}</span>}
      {similarity !== null && (
        <span className="similarity-badge" aria-label={`余弦相似度 ${similarity}%`} title={`余弦相似度 ${similarity}%`}>
          {similarity}%
        </span>
      )}
      <div className="asset-meta">
        <strong>{assetTitle(asset)}</strong>
        <span>{asset.file_format.toUpperCase()} · {formatBytes(asset.size_bytes)}</span>
        {asset.media_type === "video" && asset.segment_id && <span>{formatTimecode(asset.start_ms)} - {formatTimecode(asset.end_ms)}</span>}
      </div>
    </article>
  );
}

function similarityPercent(score: number | undefined): number | null {
  if (typeof score !== "number" || !Number.isFinite(score)) {
    return null;
  }
  return Math.max(0, Math.min(100, Math.round(score * 100)));
}
