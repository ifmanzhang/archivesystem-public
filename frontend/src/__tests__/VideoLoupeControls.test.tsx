import { fireEvent, render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { VideoLoupeControls } from "../components/video-loupe/VideoLoupeControls";
import { makeNativeStatus } from "./componentTestFactories";

afterEach(() => {
  vi.clearAllMocks();
});

function baseProps(overrides = {}) {
  return {
    nativeStatus: makeNativeStatus({ playing: true, volume: 80 }),
    reversePlaying: false,
    timeline: {
      currentMs: 5000,
      currentPercent: 50,
      durationMs: 10000,
      timelineEndMs: 10000,
      hasPlaybackRange: true,
      inPointMs: 1000,
      outPointMs: 9000,
      inPointPercent: 10,
      outPointPercent: 90,
    },
    isSeeking: false,
    setIsSeeking: vi.fn(),
    setSeekDraftMs: vi.fn(),
    selectedLutFile: "",
    autoLutLabel: "Auto LUT",
    sortedVideoLuts: [{ file: "mock.cube", name: "Mock LUT", vendor: "Test" }],
    onSelectInlineLut: vi.fn().mockResolvedValue(undefined),
    togglePlayback: vi.fn().mockResolvedValue(undefined),
    pausePlayback: vi.fn().mockResolvedValue(undefined),
    startReversePlayback: vi.fn().mockResolvedValue(undefined),
    seekTo: vi.fn().mockResolvedValue(undefined),
    jumpBy: vi.fn().mockResolvedValue(undefined),
    toggleMuted: vi.fn().mockResolvedValue(undefined),
    setVolume: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  };
}

describe("VideoLoupeControls component regressions", () => {
  it("keeps seek, LUT, transport, and volume controls wired", async () => {
    const user = userEvent.setup();
    const props = baseProps();
    const { container } = render(<VideoLoupeControls {...props} />);

    await user.selectOptions(container.querySelector(".video-lut-inline select") as HTMLSelectElement, "mock.cube");
    const slider = container.querySelector(".video-seek-slider") as HTMLInputElement;
    fireEvent.pointerDown(slider);
    fireEvent.change(slider, { target: { value: "7000" } });
    slider.value = "7000";
    fireEvent.pointerUp(slider);

    const primaryTransport = container.querySelectorAll(".video-transport-controls.primary button");
    await user.click(primaryTransport[0] as HTMLButtonElement);
    await user.click(primaryTransport[1] as HTMLButtonElement);
    await user.click(primaryTransport[2] as HTMLButtonElement);
    const secondaryTransport = container.querySelectorAll(".video-transport-controls:not(.primary) button");
    await user.click(secondaryTransport[0] as HTMLButtonElement);
    await user.click(secondaryTransport[2] as HTMLButtonElement);
    await user.click(container.querySelector(".video-audio-controls button") as HTMLButtonElement);
    fireEvent.change(container.querySelector(".video-volume-control input") as HTMLInputElement, { target: { value: "42" } });

    expect(props.onSelectInlineLut).toHaveBeenCalledWith("mock.cube");
    expect(props.setIsSeeking).toHaveBeenNthCalledWith(1, true);
    expect(props.setSeekDraftMs).toHaveBeenCalledWith(7000);
    expect(props.setIsSeeking).toHaveBeenLastCalledWith(false);
    expect(props.seekTo).toHaveBeenCalledWith(7000);
    expect(props.startReversePlayback).toHaveBeenCalledTimes(1);
    expect(props.togglePlayback).toHaveBeenCalledTimes(1);
    expect(props.pausePlayback).toHaveBeenCalledTimes(1);
    expect(props.jumpBy).toHaveBeenCalledWith(-5000);
    expect(props.jumpBy).toHaveBeenCalledWith(5000);
    expect(props.toggleMuted).toHaveBeenCalledTimes(1);
    expect(props.setVolume).toHaveBeenCalledWith(42);
  });

  it("keeps native failure and recovery choices visible in inline LUT control", async () => {
    const user = userEvent.setup();
    const props = baseProps({
      nativeStatus: makeNativeStatus({ lut_available: false, lut_path_status: "unavailable", error: "No matching local LUT" }),
    });
    const { container, rerender } = render(<VideoLoupeControls {...props} />);

    await user.selectOptions(container.querySelector(".video-lut-inline select") as HTMLSelectElement, "__none__");
    expect(props.onSelectInlineLut).toHaveBeenCalledWith("__none__");

    rerender(<VideoLoupeControls {...baseProps({ nativeStatus: makeNativeStatus({ lut_available: true, lut_path_status: "available" }) })} />);
    expect((container.querySelector(".video-lut-inline select") as HTMLSelectElement).options.length).toBeGreaterThan(1);
  });
});
