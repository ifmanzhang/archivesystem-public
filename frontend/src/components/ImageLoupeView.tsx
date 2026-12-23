import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Columns2, X } from "lucide-react";

import type { Asset } from "../types";
import { formatBytes, formatExifSummary } from "../utils/formatting";
import { basename } from "../utils/gallery";
import { WebGLImageCanvas } from "../WebGLImageCanvas";
import type { ImageLoupeController } from "../hooks/useImageLoupeAdjustments";

type ImageLoupeViewProps = {
  asset: Asset;
  loupe: ImageLoupeController;
  layoutFitKey?: string;
  onClose: () => void;
  onPrevious: () => void;
  onNext: () => void;
};

export function ImageLoupeView({ asset, loupe, layoutFitKey = "stable", onClose, onPrevious, onNext }: ImageLoupeViewProps) {
  const { stageFrameRef, fitFrameRef, fitFrame } = useLoupeFitFrame(layoutFitKey);
  const compareFitFrame =
    loupe.beforeAfter && fitFrame
      ? { width: Math.max(1, Math.floor(fitFrame.width / 2) - 10), height: fitFrame.height }
      : fitFrame;
  const displayName = basename(asset.relative_path);

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (isEditableTarget(event.target)) return;
      if (event.key === "Escape") onClose();
      if (event.key === "ArrowLeft") onPrevious();
      if (event.key === "ArrowRight") onNext();
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose, onPrevious, onNext]);

  return (
    <div className="loupe-backdrop">
      <header className="loupe-topbar">
        <div className="loupe-title-block" title={asset.relative_path}>
          <strong className="loupe-title">{displayName}</strong>
          <span>
            {asset.file_format.toUpperCase()} · {formatBytes(asset.size_bytes)} · {formatExifSummary(asset.metadata)}
          </span>
        </div>
        <label className="loupe-compare-toggle" title="同时查看原始预览和调整后预览">
          <input type="checkbox" checked={loupe.beforeAfter} onChange={(event) => loupe.setBeforeAfter(event.target.checked)} />
          <Columns2 size={15} />
          <span>对比</span>
        </label>
        <label className="loupe-zoom-control">
          <span>缩放</span>
          <select value={loupe.zoomMode} onChange={(event) => loupe.setZoomMode(event.target.value as typeof loupe.zoomMode)}>
            <option value="fit">适应</option>
            <option value="25">25%</option>
            <option value="50">50%</option>
            <option value="100">100%</option>
            <option value="200">200%</option>
            <option value="400">400%</option>
          </select>
        </label>
        <button title="关闭" onClick={onClose}>
          <X size={18} />
        </button>
      </header>
      <main className="loupe-body">
        <section ref={stageFrameRef} className="loupe-stage">
          <button className="loupe-nav previous" title="上一张" onClick={onPrevious}>
            <ChevronLeft size={28} />
          </button>
          <div ref={fitFrameRef} className={loupe.beforeAfter ? "loupe-image-wrap compare" : "loupe-image-wrap"}>
            {loupe.beforeAfter ? (
              <div className="loupe-compare-wrap">
                <div className="loupe-compare-pane">
                  <span className="loupe-compare-label">原始</span>
                  <WebGLImageCanvas
                    className="loupe-image"
                    src={loupe.originalPreviewSrc || loupe.previewSrc}
                    resetKey={`${asset.asset_id}:original`}
                    fitFrame={compareFitFrame}
                    fitKey={`${asset.asset_id}:original:${layoutFitKey}`}
                    alt={`原始 ${displayName}`}
                    zoomMode={loupe.zoomMode}
                    onZoomModeChange={loupe.setZoomMode}
                    onStatusChange={loupe.onCanvasStatus}
                  />
                </div>
                <div className="loupe-compare-pane">
                  <span className="loupe-compare-label">调整</span>
                  <WebGLImageCanvas
                    className="loupe-image"
                    src={loupe.previewSrc}
                    resetKey={`${asset.asset_id}:adjusted`}
                    fitFrame={compareFitFrame}
                    fitKey={`${loupe.fitKey}:adjusted:${layoutFitKey}`}
                    alt={`调整 ${displayName}`}
                    zoomMode={loupe.zoomMode}
                    onZoomModeChange={loupe.setZoomMode}
                    onStatusChange={loupe.onCanvasStatus}
                  />
                </div>
              </div>
            ) : (
              <WebGLImageCanvas
                className="loupe-image"
                src={loupe.previewSrc}
                resetKey={asset.asset_id}
                fitFrame={fitFrame}
                fitKey={`${loupe.fitKey}:${layoutFitKey}`}
                alt={displayName}
                zoomMode={loupe.zoomMode}
                onZoomModeChange={loupe.setZoomMode}
                onStatusChange={loupe.onCanvasStatus}
              />
            )}
          </div>
          <button className="loupe-nav next" title="下一张" onClick={onNext}>
            <ChevronRight size={28} />
          </button>
        </section>
      </main>
      <span className="loupe-status">{loupe.status}</span>
    </div>
  );
}

function useLoupeFitFrame(layoutFitKey: string) {
  const stageFrameRef = useRef<HTMLElement | null>(null);
  const fitFrameRef = useRef<HTMLDivElement | null>(null);
  const frameRef = useRef<{ width: number; height: number } | null>(null);
  const frameRequestRef = useRef<number | null>(null);
  const [fitFrame, setFitFrame] = useState<{ width: number; height: number } | null>(null);

  useLayoutEffect(() => {
    const stageElement = stageFrameRef.current;
    const wrapElement = fitFrameRef.current;
    if (!stageElement || !wrapElement) return;
    const stage = stageElement;
    const wrap = wrapElement;

    function commitFrame() {
      const measured = measureLoupeFitFrame(stage, wrap);
      const next = {
        width: Math.max(1, measured.width),
        height: Math.max(1, measured.height),
      };
      const previous = frameRef.current;
      if (previous && Math.abs(previous.width - next.width) < 0.5 && Math.abs(previous.height - next.height) < 0.5) return;
      frameRef.current = next;
      setFitFrame(next);
    }

    function scheduleFrameRead() {
      if (frameRequestRef.current !== null) cancelAnimationFrame(frameRequestRef.current);
      frameRequestRef.current = requestAnimationFrame(() => {
        frameRequestRef.current = requestAnimationFrame(() => {
          frameRequestRef.current = null;
          commitFrame();
        });
      });
    }

    commitFrame();
    scheduleFrameRead();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(scheduleFrameRead);
    const observed = new Set<Element>();
    const observe = (element: Element | null) => {
      if (!observer || !element || observed.has(element)) return;
      observer.observe(element);
      observed.add(element);
    };
    observe(stage);
    observe(wrap);
    observe(stage.closest(".library-stage"));
    observe(stage.closest(".lightroom-shell"));
    observe(stage.closest(".loupe-backdrop"));
    window.addEventListener("resize", scheduleFrameRead);
    document.addEventListener("fullscreenchange", scheduleFrameRead);
    window.visualViewport?.addEventListener("resize", scheduleFrameRead);
    window.visualViewport?.addEventListener("scroll", scheduleFrameRead);

    return () => {
      if (frameRequestRef.current !== null) {
        cancelAnimationFrame(frameRequestRef.current);
        frameRequestRef.current = null;
      }
      observer?.disconnect();
      window.removeEventListener("resize", scheduleFrameRead);
      document.removeEventListener("fullscreenchange", scheduleFrameRead);
      window.visualViewport?.removeEventListener("resize", scheduleFrameRead);
      window.visualViewport?.removeEventListener("scroll", scheduleFrameRead);
    };
  }, [layoutFitKey]);

  return { stageFrameRef, fitFrameRef, fitFrame };
}

function measureLoupeFitFrame(stageElement: HTMLElement, wrapElement: HTMLElement) {
  const stageRect = stageElement.getBoundingClientRect();
  if (stageRect.width > 0 && stageRect.height > 0) {
    const style = window.getComputedStyle(stageElement);
    const horizontalPadding = parsePixels(style.paddingLeft) + parsePixels(style.paddingRight);
    const verticalPadding = parsePixels(style.paddingTop) + parsePixels(style.paddingBottom);
    return {
      width: stageRect.width - horizontalPadding,
      height: stageRect.height - verticalPadding,
    };
  }
  const wrapRect = wrapElement.getBoundingClientRect();
  return { width: wrapRect.width, height: wrapRect.height };
}

function parsePixels(value: string) {
  const parsed = Number.parseFloat(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function isEditableTarget(target: EventTarget | null) {
  if (!(target instanceof HTMLElement)) return false;
  const tagName = target.tagName.toLowerCase();
  return tagName === "input" || tagName === "textarea" || tagName === "select" || target.isContentEditable;
}
