import { cleanup, render, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

const appStartupMock = vi.hoisted(() => ({
  state: {
    status: { unlocked: true },
    startupMessage: "",
    error: "",
    setError: vi.fn(),
    refreshStatus: vi.fn(),
  },
}));

vi.mock("../hooks/useAppStartup", () => ({
  useAppStartup: () => appStartupMock.state,
}));

vi.mock("../components/BootView", () => ({
  BootView: ({ message, error }: { message: string; error: string }) => (
    <main>
      boot {message} {error}
    </main>
  ),
}));

vi.mock("../components/UnlockView", () => ({
  UnlockView: ({ error }: { error: string }) => <main>unlock {error}</main>,
}));

vi.mock("../workspace/WorkspaceShell", () => ({
  WorkspaceShell: () => <main>workspace</main>,
}));

afterEach(() => {
  cleanup();
});

describe("App", () => {
  beforeEach(() => {
    appStartupMock.state.status = { unlocked: true };
    appStartupMock.state.startupMessage = "";
    appStartupMock.state.error = "";
    appStartupMock.state.setError = vi.fn();
    appStartupMock.state.refreshStatus = vi.fn().mockResolvedValue({ unlocked: false });
  });

  it("refreshes app status when an already-open workspace receives a locked-library error", async () => {
    appStartupMock.state.error = "本地编目库尚未打开";

    render(<App />);

    await waitFor(() => expect(appStartupMock.state.refreshStatus).toHaveBeenCalledTimes(1));
  });

  it("clears a locked-library error when the refreshed status is already unlocked", async () => {
    appStartupMock.state.error = "本地编目库尚未打开";
    appStartupMock.state.refreshStatus = vi.fn().mockResolvedValue({ unlocked: true });

    render(<App />);

    await waitFor(() => expect(appStartupMock.state.setError).toHaveBeenCalledWith(""));
  });

  it("does not refresh status for unrelated workspace errors", async () => {
    appStartupMock.state.error = "读取素材失败";

    render(<App />);

    await new Promise((resolve) => window.setTimeout(resolve, 0));
    expect(appStartupMock.state.refreshStatus).not.toHaveBeenCalled();
  });
});
