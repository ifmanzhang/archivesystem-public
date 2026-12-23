import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  LazyStorageManagementWorkspace,
  LazyStorageRightRailSummary,
  LazyStorageSidebar,
  preloadStoragePresentation,
} from "../lazyPresentation";
import type {
  StorageManagementWorkspaceProps,
  StorageRightRailSummaryProps,
  StorageSidebarProps,
} from "../presentationContracts";

vi.mock("../presentation", () => ({
  StorageManagementWorkspace: () => <div>storage workspace presentation</div>,
  StorageRightRailSummary: () => <div>storage right rail presentation</div>,
  StorageSidebar: () => <div>storage sidebar presentation</div>,
}));

afterEach(() => cleanup());

describe("storage lazy presentation", () => {
  it("reuses one cached presentation promise", async () => {
    const first = preloadStoragePresentation();
    const second = preloadStoragePresentation();

    expect(first).toBe(second);
    await first;
  });

  it("exposes all three presentation surfaces through the shared boundary", async () => {
    render(
      <>
        <LazyStorageManagementWorkspace {...({} as StorageManagementWorkspaceProps)} />
        <LazyStorageSidebar {...({} as StorageSidebarProps)} />
        <LazyStorageRightRailSummary {...({} as StorageRightRailSummaryProps)} />
      </>,
    );

    expect(await screen.findByText("storage workspace presentation")).toBeTruthy();
    expect(await screen.findByText("storage sidebar presentation")).toBeTruthy();
    expect(await screen.findByText("storage right rail presentation")).toBeTruthy();
  });
});
