import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { MouseEvent as ReactMouseEvent, PointerEvent as ReactPointerEvent, WheelEvent as ReactWheelEvent } from "react";
import {
  WEBGL_UNPACK_FLIP_Y,
  createContext,
  createResources,
  disposeImageSource,
  imageSourceHeight,
  imageSourceWidth,
  loadImageSource,
} from "./webglImageCanvasCore";
import type { GLResourceState, LoadedImageSource, TransformState } from "./webglImageCanvasCore";

export { WEBGL_IMAGE_TEXCOORDS, WEBGL_UNPACK_FLIP_Y } from "./webglImageCanvasCore";

type WebGLImageCanvasProps = {
  src: string;
  resetKey: string;
  className?: string;
  alt?: string;
  zoomMode?: ZoomMode;
  fitFrame?: { width: number; height: number } | null;
  fitKey?: string | number;
  onZoomModeChange?: (mode: ZoomMode) => void;
  onStatusChange?: (status: string) => void;
};

export type ZoomMode = "fit" | "25" | "50" | "100" | "200" | "400";

type ImageState = {
  width: number;
  height: number;
};

export function WebGLImageCanvas({
  src,
  resetKey,
  className,
  alt = "",
  zoomMode = "fit",
  fitFrame,
  fitKey,
  onZoomModeChange,
  onStatusChange,
}: WebGLImageCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const imageRef = useRef<LoadedImageSource | null>(null);
  const glRef = useRef<GLResourceState | null>(null);
  const imageStateRef = useRef<ImageState | null>(null);
  const transformRef = useRef<TransformState>({ zoom: 1, offsetX: 0, offsetY: 0 });
  const dragRef = useRef<{ active: boolean; moved: boolean; x: number; y: number }>({ active: false, moved: false, x: 0, y: 0 });
  const animationRef = useRef<number | null>(null);
  const resizeFrameRef = useRef<number | null>(null);
  const clickTimerRef = useRef<number | null>(null);
  const interactionReadyAtRef = useRef(0);
  const loadTokenRef = useRef(0);
  const [fallback, setFallback] = useState(false);

  useEffect(() => {
    if (fallback) releaseResources();
  }, [fallback]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const gl = createContext(canvas);
    if (!gl) {
      setFallback(true);
      onStatusChange?.("WebGL 不可用，使用普通图片预览");
      return;
    }

    const resources = createResources(gl);
    if (!resources) {
      setFallback(true);
      onStatusChange?.("WebGL 初始化失败，使用普通图片预览");
      return;
    }

    glRef.current = resources;
    onStatusChange?.("WebGL 画布已就绪");

    const handleContextLost = (event: Event) => {
      event.preventDefault();
      releaseResources();
      setFallback(true);
      onStatusChange?.("WebGL context lost，已切换到普通图片预览");
    };
    canvas.addEventListener("webglcontextlost", handleContextLost);

    return () => {
      canvas.removeEventListener("webglcontextlost", handleContextLost);
      releaseResources();
    };
  }, []);

  useEffect(() => {
    if (fallback) return;
    const token = ++loadTokenRef.current;
    imageStateRef.current = null;
    transformRef.current = { zoom: 1, offsetX: 0, offsetY: 0 };
    interactionReadyAtRef.current = performance.now() + 450;
    disposeImageSource(imageRef.current);
    imageRef.current = null;
    if (!src) return;
    onStatusChange?.("正在加载预览图...");

    loadImageSource(src)
      .then((image) => {
        if (token !== loadTokenRef.current) {
          disposeImageSource(image);
          return;
        }
        imageRef.current = image;
        uploadImage(image);
        refreshLayout();
        onStatusChange?.("WebGL 预览已加载");
      })
      .catch(() => {
        if (token !== loadTokenRef.current) return;
        setFallback(true);
        onStatusChange?.("图片加载失败，使用普通图片预览");
      });

    return () => {
      loadTokenRef.current += 1;
    };
  }, [src, resetKey, fallback]);

  useLayoutEffect(() => {
    if (fallback) return;
    const canvas = canvasRef.current;
    if (!canvas) return;

    const resize = () => {
      scheduleLayoutRefresh();
    };
    resize();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(resize);
    const observed = new Set<Element>();
    let element: HTMLElement | null = canvas;
    for (let depth = 0; element && depth < 8; depth += 1) {
      if (observer && !observed.has(element)) {
        observer.observe(element);
        observed.add(element);
      }
      element = element.parentElement;
    }
    window.addEventListener("resize", resize);
    document.addEventListener("fullscreenchange", resize);
    window.visualViewport?.addEventListener("resize", resize);
    window.visualViewport?.addEventListener("scroll", resize);

    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", resize);
      document.removeEventListener("fullscreenchange", resize);
      window.visualViewport?.removeEventListener("resize", resize);
      window.visualViewport?.removeEventListener("scroll", resize);
    };
  }, [fallback, zoomMode]);

  useLayoutEffect(() => {
    if (fallback) return;
    refreshLayout();
  }, [zoomMode, resetKey, fitKey, fitFrame?.width, fitFrame?.height, fallback]);

  function releaseResources() {
    if (animationRef.current !== null) {
      cancelAnimationFrame(animationRef.current);
      animationRef.current = null;
    }
    if (resizeFrameRef.current !== null) {
      cancelAnimationFrame(resizeFrameRef.current);
      resizeFrameRef.current = null;
    }
    clearClickTimer();
    disposeImageSource(imageRef.current);
    imageRef.current = null;
    const resources = glRef.current;
    if (!resources) return;
    const { gl } = resources;
    if (resources.texture) gl.deleteTexture(resources.texture);
    gl.deleteBuffer(resources.positionBuffer);
    gl.deleteBuffer(resources.texcoordBuffer);
    gl.deleteProgram(resources.program);
    glRef.current = null;
  }

  function uploadImage(image: LoadedImageSource) {
    const resources = glRef.current;
    const canvas = canvasRef.current;
    if (!resources || !canvas) return;
    const { gl } = resources;
    const imageWidth = imageSourceWidth(image);
    const imageHeight = imageSourceHeight(image);

    if (resources.texture) {
      gl.deleteTexture(resources.texture);
      resources.texture = null;
    }

    const maxTextureSize = gl.getParameter(gl.MAX_TEXTURE_SIZE) as number;
    if (imageWidth > maxTextureSize || imageHeight > maxTextureSize) {
      setFallback(true);
      onStatusChange?.(`图片超过 WebGL texture 限制 ${maxTextureSize}px，使用普通图片预览`);
      return;
    }

    const texture = gl.createTexture();
    if (!texture) {
      setFallback(true);
      onStatusChange?.("创建 WebGL texture 失败，使用普通图片预览");
      return;
    }

    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, WEBGL_UNPACK_FLIP_Y);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
    resources.texture = texture;

    imageStateRef.current = {
      width: imageWidth,
      height: imageHeight,
    };
  }

  function resizeCanvas() {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = viewportFrame();
    const dpr = window.devicePixelRatio || 1;
    const width = Math.max(1, Math.floor(rect.width * dpr));
    const height = Math.max(1, Math.floor(rect.height * dpr));
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
  }

  function refreshLayout() {
    resizeCanvas();
    if (zoomMode === "fit") {
      resetToFit();
    } else {
      applyZoomMode(zoomMode);
    }
    renderImmediately();
  }

  function scheduleLayoutRefresh() {
    if (resizeFrameRef.current !== null) {
      cancelAnimationFrame(resizeFrameRef.current);
    }
    resizeFrameRef.current = requestAnimationFrame(() => {
      resizeFrameRef.current = requestAnimationFrame(() => {
        resizeFrameRef.current = null;
        refreshLayout();
      });
    });
  }

  function resetToFit() {
    transformRef.current = { zoom: 1, offsetX: 0, offsetY: 0 };
  }

  function fittedDrawSize() {
    const image = imageStateRef.current;
    const canvas = canvasRef.current;
    if (!image || !canvas) return { width: 2, height: 2 };
    const frame = viewportFrame();
    const canvasAspect = Math.max(1, frame.width) / Math.max(1, frame.height);
    const imageAspect = image.width / Math.max(1, image.height);
    let width = 2;
    let height = 2 * (image.height / Math.max(1, image.width)) * canvasAspect;
    if (height > 2) {
      height = 2;
      width = 2 * imageAspect / canvasAspect;
    }
    return { width, height };
  }

  function zoomForPercent(percent: number) {
    const image = imageStateRef.current;
    const canvas = canvasRef.current;
    if (!image || !canvas) return 1;
    const fit = fittedDrawSize();
    const frame = viewportFrame();
    const actualZoom = image.width / Math.max(1, (fit.width / 2) * frame.width);
    return Math.max(0.05, Math.min(48, actualZoom * (percent / 100)));
  }

  function applyZoomMode(mode: ZoomMode, anchor?: { x: number; y: number }) {
    if (mode === "fit") {
      resetToFit();
      return;
    }
    const nextZoom = zoomForPercent(Number(mode));
    const current = transformRef.current;
    if (current.zoom <= 0) {
      transformRef.current = { zoom: nextZoom, offsetX: 0, offsetY: 0 };
      return;
    }
    const zoomAnchor = anchor ?? { x: 0, y: 0 };
    const ratio = nextZoom / current.zoom;
    transformRef.current = {
      zoom: nextZoom,
      offsetX: zoomAnchor.x - (zoomAnchor.x - current.offsetX) * ratio,
      offsetY: zoomAnchor.y - (zoomAnchor.y - current.offsetY) * ratio,
    };
  }

  function clearClickTimer() {
    if (clickTimerRef.current === null) return;
    window.clearTimeout(clickTimerRef.current);
    clickTimerRef.current = null;
  }

  function toggleFitAndActual(anchor?: { x: number; y: number }) {
    const current = transformRef.current;
    if (Math.abs(current.zoom - zoomForPercent(100)) < 0.08) {
      resetToFit();
      onZoomModeChange?.("fit");
    } else {
      applyZoomMode("100", anchor);
      onZoomModeChange?.("100");
    }
    requestRender();
  }

  function requestRender() {
    if (animationRef.current !== null) return;
    animationRef.current = requestAnimationFrame(() => {
      animationRef.current = null;
      render();
    });
  }

  function renderImmediately() {
    if (animationRef.current !== null) {
      cancelAnimationFrame(animationRef.current);
      animationRef.current = null;
    }
    render();
  }

  function render() {
    const resources = glRef.current;
    const image = imageStateRef.current;
    if (!resources || !image || !resources.texture) return;
    const { gl } = resources;
    const transform = transformRef.current;

    gl.viewport(0, 0, gl.canvas.width, gl.canvas.height);
    gl.clearColor(0, 0, 0, 1);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.useProgram(resources.program);

    gl.bindBuffer(gl.ARRAY_BUFFER, resources.positionBuffer);
    gl.enableVertexAttribArray(resources.positionLocation);
    gl.vertexAttribPointer(resources.positionLocation, 2, gl.FLOAT, false, 0, 0);

    gl.bindBuffer(gl.ARRAY_BUFFER, resources.texcoordBuffer);
    gl.enableVertexAttribArray(resources.texcoordLocation);
    gl.vertexAttribPointer(resources.texcoordLocation, 2, gl.FLOAT, false, 0, 0);

    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, resources.texture);
    gl.uniform1i(resources.samplerLocation, 0);
    const fit = fittedDrawSize();
    gl.uniform2f(resources.scaleLocation, (fit.width * transform.zoom) / 2, (fit.height * transform.zoom) / 2);
    gl.uniform2f(resources.offsetLocation, transform.offsetX, transform.offsetY);
    gl.drawArrays(gl.TRIANGLES, 0, 6);
  }

  function pointerToNdc(event: ReactPointerEvent<HTMLCanvasElement> | ReactWheelEvent<HTMLCanvasElement> | ReactMouseEvent<HTMLCanvasElement>) {
    const canvas = canvasRef.current;
    if (!canvas) return { x: 0, y: 0 };
    const rect = canvas.getBoundingClientRect();
    return {
      x: ((event.clientX - rect.left) / Math.max(1, rect.width)) * 2 - 1,
      y: -(((event.clientY - rect.top) / Math.max(1, rect.height)) * 2 - 1),
    };
  }

  function interactionsReady() {
    return performance.now() >= interactionReadyAtRef.current;
  }

  function handleWheel(event: ReactWheelEvent<HTMLCanvasElement>) {
    event.preventDefault();
    if (!interactionsReady()) return;
    if (!imageStateRef.current) return;
    const pointer = pointerToNdc(event);
    const current = transformRef.current;
    const zoomFactor = Math.exp(-event.deltaY * 0.0015);
    const nextZoom = Math.max(0.05, Math.min(48, current.zoom * zoomFactor));
    const ratio = nextZoom / current.zoom;
    transformRef.current = {
      zoom: nextZoom,
      offsetX: pointer.x - (pointer.x - current.offsetX) * ratio,
      offsetY: pointer.y - (pointer.y - current.offsetY) * ratio,
    };
    requestRender();
  }

  function handlePointerDown(event: ReactPointerEvent<HTMLCanvasElement>) {
    if (!interactionsReady()) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = { active: true, moved: false, x: event.clientX, y: event.clientY };
  }

  function handlePointerMove(event: ReactPointerEvent<HTMLCanvasElement>) {
    const drag = dragRef.current;
    const canvas = canvasRef.current;
    if (!drag.active || !canvas) return;
    const dx = event.clientX - drag.x;
    const dy = event.clientY - drag.y;
    dragRef.current = { active: true, moved: drag.moved || Math.abs(dx) + Math.abs(dy) > 3, x: event.clientX, y: event.clientY };
    const transform = transformRef.current;
    const rect = viewportFrame();
    transformRef.current = {
      ...transform,
      offsetX: transform.offsetX + (dx * 2) / Math.max(1, rect.width),
      offsetY: transform.offsetY - (dy * 2) / Math.max(1, rect.height),
    };
    requestRender();
  }

  function handlePointerUp(event: ReactPointerEvent<HTMLCanvasElement>) {
    event.currentTarget.releasePointerCapture(event.pointerId);
    dragRef.current.active = false;
  }

  function handleClick(event: ReactMouseEvent<HTMLCanvasElement>) {
    if (!interactionsReady()) return;
    if (dragRef.current.moved || !imageStateRef.current || event.detail > 1) return;
    const pointer = pointerToNdc(event);
    clearClickTimer();
    clickTimerRef.current = window.setTimeout(() => {
      clickTimerRef.current = null;
      toggleFitAndActual(pointer);
    }, 160);
  }

  function handleDoubleClick(event: ReactMouseEvent<HTMLCanvasElement>) {
    if (!interactionsReady()) return;
    if (dragRef.current.moved || !imageStateRef.current) return;
    event.preventDefault();
    clearClickTimer();
    toggleFitAndActual(pointerToNdc(event));
  }

  if (fallback) {
    return <img className={className} src={src} alt={alt} draggable={false} />;
  }

  return (
    <canvas
      ref={canvasRef}
      className={className}
      aria-label={alt}
      onWheel={handleWheel}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerCancel={handlePointerUp}
      onClick={handleClick}
      onDoubleClick={handleDoubleClick}
    />
  );

  function viewportFrame() {
    const canvas = canvasRef.current;
    const explicitWidth = fitFrame?.width ?? 0;
    const explicitHeight = fitFrame?.height ?? 0;
    if (Number.isFinite(explicitWidth) && Number.isFinite(explicitHeight) && explicitWidth > 0 && explicitHeight > 0) {
      return { width: explicitWidth, height: explicitHeight };
    }
    const rect = canvas?.getBoundingClientRect();
    return { width: Math.max(1, rect?.width ?? 1), height: Math.max(1, rect?.height ?? 1) };
  }
}
