import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ImageAdjustmentPanel } from "../components/ImageAdjustmentPanel";
import { ImageLoupeView } from "../components/ImageLoupeView";
import { InspectorPanel } from "../components/InspectorPanel";
import type { ImageLoupeController } from "../hooks/useImageLoupeAdjustments";
import { defaultAdjustmentBaseline, defaultImageAdjustments } from "../hooks/useImageLoupeAdjustments";
import { makeAsset } from "./componentTestFactories";

vi.mock("../api", () => ({
  assetsApi: {
    setTags: vi.fn(),
  },
  videoApi: {
    videoShots: vi.fn().mockResolvedValue({ shots: [] }),
    videoLutStatus: vi.fn().mockResolvedValue({ luts: [] }),
    processVideos: vi.fn(),
    processVideoStage: vi.fn(),
    setVideoLut: vi.fn(),
  },
  searchApi: {
    addToCollection: vi.fn(),
  },
}));

vi.mock("../WebGLImageCanvas", () => ({
  WebGLImageCanvas: ({
    alt,
    className,
    fitFrame,
    fitKey,
    src,
  }: {
    alt: string;
    className?: string;
    fitFrame?: { width: number; height: number } | null;
    fitKey?: string | number;
    src?: string;
  }) => (
    <canvas
      aria-label={alt}
      className={className}
      data-fit-frame={fitFrame ? `${Math.round(fitFrame.width)}x${Math.round(fitFrame.height)}` : "none"}
      data-fit-key={fitKey}
      data-src={src}
    />
  ),
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("ImageLoupeView component regressions", () => {
  it("keeps long filenames available in the center loupe without rendering a private side panel", async () => {
    const relativePath = "2026/05/very-long-portrait-filename-with-client-and-location-details-that-should-not-disappear.ARW";
    const loupe = makeLoupeController();

    const { container } = render(
      <ImageLoupeView
        asset={makeAsset({ asset_id: "portrait", relative_path: relativePath, file_format: "arw", is_raw: true })}
        loupe={loupe}
        layoutFitKey="bottom-120|top-expanded"
        onClose={vi.fn()}
        onPrevious={vi.fn()}
        onNext={vi.fn()}
      />,
    );

    expect(screen.getByTitle(relativePath)).toBeTruthy();
    expect(screen.getAllByText("very-long-portrait-filename-with-client-and-location-details-that-should-not-disappear.ARW").length).toBeGreaterThan(0);
    const canvas = screen.getByLabelText("very-long-portrait-filename-with-client-and-location-details-that-should-not-disappear.ARW");
    expect(canvas).toBeTruthy();
    expect(canvas.getAttribute("data-fit-key")).toBe("fit-key:bottom-120|top-expanded");
    await waitFor(() => expect(canvas.getAttribute("data-fit-frame")).toBe("1x1"));
    expect(container.querySelector(".loupe-side-panel")).toBeNull();
  });

  it("recomputes the fit frame when the shell center stage shrinks again", async () => {
    const relativePath = "2026/05/fit-frame-regression.ARW";
    const loupe = makeLoupeController();
    let stageHeight = 600;
    const rectSpy = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function getMockRect(this: HTMLElement) {
      if (this.classList.contains("loupe-stage")) {
        return makeRect(900, stageHeight);
      }
      if (this.classList.contains("loupe-image-wrap")) {
        return makeRect(900, stageHeight);
      }
      return makeRect(0, 0);
    });

    try {
      const { rerender } = render(
        <ImageLoupeView
          asset={makeAsset({ asset_id: "fit-frame", relative_path: relativePath, file_format: "arw", is_raw: true })}
          loupe={loupe}
          layoutFitKey="bottom-collapsed|top-collapsed"
          onClose={vi.fn()}
          onPrevious={vi.fn()}
          onNext={vi.fn()}
        />,
      );

      const canvas = screen.getByLabelText("fit-frame-regression.ARW");
      await waitFor(() => expect(canvas.getAttribute("data-fit-frame")).toBe("900x600"));

      stageHeight = 360;
      rerender(
        <ImageLoupeView
          asset={makeAsset({ asset_id: "fit-frame", relative_path: relativePath, file_format: "arw", is_raw: true })}
          loupe={loupe}
          layoutFitKey="bottom-240|top-expanded"
          onClose={vi.fn()}
          onPrevious={vi.fn()}
          onNext={vi.fn()}
        />,
      );

      await waitFor(() => expect(canvas.getAttribute("data-fit-frame")).toBe("900x360"));
    } finally {
      rectSpy.mockRestore();
    }
  });

  it("can show original and adjusted previews side by side without adding a new backend route", async () => {
    const relativePath = "2026/05/before-after.ARW";
    const loupe = makeLoupeController();
    loupe.beforeAfter = true;
    loupe.originalPreviewSrc = "/api/assets/before-after/preview?v=original";
    loupe.previewSrc = "/api/assets/before-after/adjusted-preview?v=adjusted";

    render(
      <ImageLoupeView
        asset={makeAsset({ asset_id: "before-after", relative_path: relativePath, file_format: "arw", is_raw: true })}
        loupe={loupe}
        layoutFitKey="compare"
        onClose={vi.fn()}
        onPrevious={vi.fn()}
        onNext={vi.fn()}
      />,
    );

    expect(screen.getByLabelText("原始 before-after.ARW").getAttribute("data-src")).toBe("/api/assets/before-after/preview?v=original");
    expect(screen.getByLabelText("调整 before-after.ARW").getAttribute("data-src")).toBe("/api/assets/before-after/adjusted-preview?v=adjusted");
    expect(screen.getByText("原始")).toBeTruthy();
    expect(screen.getByText("调整")).toBeTruthy();
  });

  it("shows loupe adjustment controls and final-output histogram in the existing right rail", () => {
    const loupe = makeLoupeController();

    render(
      <InspectorPanel
        asset={makeAsset({ asset_id: "adjusted", relative_path: "Day1/raw-file.ARW", file_format: "arw", is_raw: true })}
        collections={[]}
        hidePreview
        loupeActive
        imageLoupe={loupe}
        thumbnailReloadToken={0}
        collapsed={false}
        showSimilarAction
        onToggleCollapsed={vi.fn()}
        onClose={vi.fn()}
        onSimilar={vi.fn()}
        onSaved={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /调整/ }));
    const histogram = screen.getByRole("img", { name: "最终输出 RGB 通道直方图" });
    expect(histogram).toBeTruthy();
    expect(histogram.querySelectorAll(".histogram-bars rect").length).toBe(3);
    expect(histogram.querySelector(".histogram-area")).toBeNull();
    histogram.querySelectorAll(".histogram-outline").forEach((path) => {
      expect((path as SVGPathElement).style.fill).toBe("none");
    });
    expect((screen.getByLabelText("色温") as HTMLInputElement).value).toBe("5600");
    fireEvent.change(screen.getByLabelText("曝光"), { target: { value: "0.5" } });
    expect(loupe.updateAdjustment).toHaveBeenCalledWith("exposure_ev", 0.5);
  });

  it("lets the adjustment panel save/apply presets and copy adjustments to visible images", async () => {
    const loupe = makeLoupeController();
    loupe.presets = [
      {
        preset_id: "preset-1",
        name: "日常增强",
        adjustments: loupe.adjustments,
        version: 1,
        created_at: "2026-05-28T00:00:00Z",
        updated_at: "2026-05-28T00:00:00Z",
      },
    ];
    const promptSpy = vi.spyOn(window, "prompt").mockReturnValue("新预设");
    const copyToVisible = vi.fn().mockResolvedValue(undefined);

    render(<ImageAdjustmentPanel controller={loupe} copyTargetCount={3} onCopyToVisible={copyToVisible} />);

    await waitFor(() => expect((screen.getByLabelText("调整预设") as HTMLSelectElement).value).toBe("preset-1"));
    fireEvent.click(screen.getByRole("button", { name: "应用预设" }));
    expect(loupe.applyPreset).toHaveBeenCalledWith(loupe.presets[0]);

    fireEvent.click(screen.getByRole("button", { name: /保存/ }));
    await waitFor(() => expect(loupe.savePreset).toHaveBeenCalledWith("新预设"));

    fireEvent.click(screen.getByRole("button", { name: /复制到当前列表 3 张/ }));
    await waitFor(() => expect(copyToVisible).toHaveBeenCalledTimes(1));
    promptSpy.mockRestore();
  });

  it("adds curve points with a single click and deletes non-endpoints with double click", () => {
    const loupe = makeLoupeController();
    loupe.activeCurve = "luma";
    const { container } = render(<ImageAdjustmentPanel controller={loupe} />);
    const svg = container.querySelector(".curve-canvas") as SVGSVGElement;
    svg.getBoundingClientRect = () =>
      ({
        left: 0,
        top: 0,
        width: 160,
        height: 160,
        right: 160,
        bottom: 160,
        x: 0,
        y: 0,
        toJSON: () => {},
      }) as DOMRect;

    fireEvent.click(svg, { clientX: 80, clientY: 80, detail: 1 });
    expect(loupe.updateCurve).toHaveBeenCalledWith("luma", expect.arrayContaining([expect.objectContaining({ x: expect.any(Number), y: expect.any(Number) })]));

    const middlePoint = container.querySelectorAll(".curve-point")[1];
    fireEvent.doubleClick(middlePoint);
    expect(loupe.updateCurve).toHaveBeenLastCalledWith("luma", [
      { x: 0, y: 0 },
      { x: 65535, y: 65535 },
    ]);
  });

  it("keeps the curve point drag active after the dragged point rerenders", () => {
    const baseLoupe = makeLoupeController();
    baseLoupe.activeCurve = "luma";
    baseLoupe.adjustments = {
      ...baseLoupe.adjustments,
      curves: {
        ...baseLoupe.adjustments.curves,
        luma: [
          { x: 0, y: 0 },
          { x: 32768, y: 32768 },
          { x: 65535, y: 65535 },
        ],
      },
    };
    const updateCurve = vi.fn();

    function StatefulPanel() {
      const [points, setPoints] = useState(baseLoupe.adjustments.curves.luma);
      const controller: ImageLoupeController = {
        ...baseLoupe,
        adjustments: {
          ...baseLoupe.adjustments,
          curves: {
            ...baseLoupe.adjustments.curves,
            luma: points,
          },
        },
        updateCurve: vi.fn((channel, nextPoints) => {
          updateCurve(channel, nextPoints);
          setPoints(nextPoints);
        }),
      };
      return <ImageAdjustmentPanel controller={controller} />;
    }

    const { container } = render(<StatefulPanel />);
    const svg = container.querySelector(".curve-canvas") as SVGSVGElement;
    svg.getBoundingClientRect = () => makeRect(160, 160);
    svg.setPointerCapture = vi.fn();
    svg.hasPointerCapture = vi.fn().mockReturnValue(true);
    svg.releasePointerCapture = vi.fn();

    const middlePoint = container.querySelectorAll(".curve-point")[1] as SVGCircleElement;
    fireEvent.pointerDown(middlePoint, { pointerId: 1, clientX: 96, clientY: 64 });
    expect(container.querySelectorAll(".curve-point")[1]).toBe(middlePoint);
    expect(svg.setPointerCapture).toHaveBeenCalledTimes(1);

    const callsAfterPointerDown = updateCurve.mock.calls.length;
    fireEvent.pointerMove(svg, { pointerId: 1, clientX: 120, clientY: 40 });
    expect(updateCurve.mock.calls.length).toBeGreaterThanOrEqual(callsAfterPointerDown);

    fireEvent.pointerUp(svg, { pointerId: 1 });
    expect(svg.releasePointerCapture).toHaveBeenCalledTimes(1);
  });
});

function makeLoupeController(): ImageLoupeController {
  const baseline = { ...defaultAdjustmentBaseline(), temperature_kelvin: 5600, source: "rawpy_camera_whitebalance" };
  return {
    active: true,
    originalPreviewSrc: "/preview/original",
    previewSrc: "/preview/asset-1",
    status: "已生成 RAW 匹配预览",
    zoomMode: "fit",
    setZoomMode: vi.fn(),
    beforeAfter: false,
    setBeforeAfter: vi.fn(),
    fitKey: "fit-key",
    adjustments: defaultImageAdjustments(baseline),
    baseline,
    histogram: {
      bins: 256,
      r: Array.from({ length: 256 }, (_, index) => (index === 64 ? 10 : 0)),
      g: Array.from({ length: 256 }, (_, index) => (index === 128 ? 15 : 0)),
      b: Array.from({ length: 256 }, (_, index) => (index === 192 ? 12 : 0)),
      max_count: 15,
    },
    histogramStatus: "显示最终调整输出",
    presets: [],
    presetsLoading: false,
    presetStatus: "",
    ready: true,
    activeCurve: "luma",
    setActiveCurve: vi.fn(),
    updateAdjustment: vi.fn(),
    updateCurve: vi.fn(),
    resetAdjustmentGroup: vi.fn(),
    resetWhiteBalance: vi.fn(),
    resetBasicAdjustments: vi.fn(),
    resetAllCurves: vi.fn(),
    resetAllAdjustments: vi.fn(),
    refreshPresets: vi.fn(),
    savePreset: vi.fn().mockResolvedValue(undefined),
    applyPreset: vi.fn(),
    deletePreset: vi.fn().mockResolvedValue(undefined),
    copyAdjustmentsTo: vi.fn().mockResolvedValue({ copied: 0, skipped: 0, results: [] }),
    onCanvasStatus: vi.fn(),
  };
}

function makeRect(width: number, height: number) {
  return {
    left: 0,
    top: 0,
    width,
    height,
    right: width,
    bottom: height,
    x: 0,
    y: 0,
    toJSON: () => {},
  } as DOMRect;
}
