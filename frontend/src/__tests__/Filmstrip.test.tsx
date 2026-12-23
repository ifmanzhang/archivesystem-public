import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Filmstrip } from "../components/Filmstrip";
import { makeAsset } from "./componentTestFactories";

vi.mock("../components/ThumbnailPreview", () => ({
  ThumbnailPreview: ({ asset }: { asset: { asset_id: string } }) => <span data-testid={`film-thumb-${asset.asset_id}`} />,
}));

class MockResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

if (!globalThis.ResizeObserver) {
  globalThis.ResizeObserver = MockResizeObserver as unknown as typeof ResizeObserver;
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("Filmstrip selection visibility", () => {
  it("keeps a selected asset outside the initial window rendered and selectable", async () => {
    const assets = Array.from({ length: 160 }, (_, index) =>
      makeAsset({ asset_id: `asset-${index}`, relative_path: `Day1/image-${index}.jpg` }),
    );
    const onSelect = vi.fn();

    render(
      <Filmstrip
        assets={assets}
        selectedId="asset-150"
        thumbnailReloadToken={0}
        onSelect={onSelect}
        onOpen={vi.fn()}
        onOpenInExplorer={vi.fn()}
      />,
    );

    const selectedThumb = await screen.findByTitle("Day1/image-150.jpg");
    await waitFor(() => expect(selectedThumb.classList.contains("selected")).toBe(true));

    fireEvent.click(selectedThumb);

    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ asset_id: "asset-150" }));
  });

  it("uses the rendered thumbnail width when scrolling the final asset into view", async () => {
    const originalClientWidth = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientWidth");
    const originalClientHeight = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientHeight");
    const originalRect = HTMLElement.prototype.getBoundingClientRect;
    Object.defineProperty(HTMLElement.prototype, "clientWidth", {
      configurable: true,
      get() {
        return this.classList.contains("filmstrip") ? 300 : 0;
      },
    });
    Object.defineProperty(HTMLElement.prototype, "clientHeight", {
      configurable: true,
      get() {
        return this.classList.contains("filmstrip") ? 110 : 0;
      },
    });
    HTMLElement.prototype.getBoundingClientRect = function () {
      if (this.classList.contains("film-thumb")) {
        return { width: 120, height: 90, left: 0, right: 120, top: 0, bottom: 90, x: 0, y: 0, toJSON: () => ({}) } as DOMRect;
      }
      return originalRect.call(this);
    };

    try {
      const assets = Array.from({ length: 160 }, (_, index) =>
        makeAsset({ asset_id: `asset-${index}`, relative_path: `Day1/image-${index}.jpg` }),
      );

      const { container } = render(
        <Filmstrip
          assets={assets}
          selectedId="asset-159"
          thumbnailReloadToken={0}
          onSelect={vi.fn()}
          onOpen={vi.fn()}
          onOpenInExplorer={vi.fn()}
        />,
      );

      const strip = container.querySelector(".filmstrip") as HTMLElement;
      await screen.findByTitle("Day1/image-159.jpg");
      await waitFor(() => expect(strip.scrollLeft).toBeGreaterThan(18000));
    } finally {
      if (originalClientWidth) Object.defineProperty(HTMLElement.prototype, "clientWidth", originalClientWidth);
      if (originalClientHeight) Object.defineProperty(HTMLElement.prototype, "clientHeight", originalClientHeight);
      HTMLElement.prototype.getBoundingClientRect = originalRect;
    }
  });
});
