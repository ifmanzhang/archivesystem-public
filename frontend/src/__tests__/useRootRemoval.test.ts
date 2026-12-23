import { beforeEach, describe, expect, it, vi } from "vitest";
import { useRootRemoval } from "../hooks/useRootRemoval";
import { makeRoot } from "./componentTestFactories";

const apiMocks = vi.hoisted(() => ({
  createCleanupPlan: vi.fn(),
  executeCleanupPlan: vi.fn(),
  removeRoot: vi.fn(),
}));

vi.mock("../api/roots", () => ({
  rootsApi: { removeRoot: apiMocks.removeRoot },
}));

vi.mock("../features/storage/api/storage", () => ({
  storageApi: {
    createCleanupPlan: apiMocks.createCleanupPlan,
    executeCleanupPlan: apiMocks.executeCleanupPlan,
  },
}));

describe("useRootRemoval cleanup boundary", () => {
  beforeEach(() => {
    apiMocks.createCleanupPlan.mockReset();
    apiMocks.executeCleanupPlan.mockReset();
    apiMocks.removeRoot.mockReset();
  });

  it("removes the root only after cleanup completes", async () => {
    apiMocks.createCleanupPlan.mockResolvedValue({ plan_id: "plan-1", plan_hash: "hash-1" });
    apiMocks.executeCleanupPlan.mockResolvedValue({ status: "completed" });
    apiMocks.removeRoot.mockResolvedValue({});
    const root = makeRoot();
    const controls = createControls(root.root_id);

    await controls.controller.removeRootAfterCleanup(root, ["thumbnails"]);

    expect(apiMocks.createCleanupPlan).toHaveBeenCalledWith({ root_id: root.root_id, folder_path: null, types: ["thumbnails"] });
    expect(apiMocks.executeCleanupPlan).toHaveBeenCalledWith({ plan_id: "plan-1", plan_hash: "hash-1" });
    expect(apiMocks.removeRoot).toHaveBeenCalledWith(root.root_id, false);
    expect(controls.setRootDeleteTarget).toHaveBeenCalledWith(null);
    expect(controls.refreshAll).toHaveBeenCalledWith({ forceAssets: true });
    expect(controls.setError).not.toHaveBeenCalled();
  });

  it("keeps the root when cleanup reports failures", async () => {
    apiMocks.createCleanupPlan.mockResolvedValue({ plan_id: "plan-1", plan_hash: "hash-1" });
    apiMocks.executeCleanupPlan.mockResolvedValue({ status: "failed", failures: [{ path: "derived/file" }] });
    const root = makeRoot();
    const controls = createControls(root.root_id);

    await controls.controller.removeRootAfterCleanup(root, ["thumbnails"]);

    expect(apiMocks.removeRoot).not.toHaveBeenCalled();
    expect(controls.setRootDeleteTarget).not.toHaveBeenCalled();
    expect(controls.refreshAll).not.toHaveBeenCalled();
    expect(controls.setError).toHaveBeenCalledWith("清理未完成，失败项 1 个。目录不会被移除，请先重试清理。");
  });
});

function createControls(selectedRootId: string) {
  const setSelectedRootId = vi.fn();
  const setSelectedFolderPath = vi.fn();
  const setSelectedFolders = vi.fn();
  const setSelected = vi.fn();
  const setCenterMode = vi.fn();
  const setRootDeleteTarget = vi.fn();
  const setError = vi.fn();
  const refreshAll = vi.fn().mockResolvedValue(undefined);
  return {
    controller: useRootRemoval({
      selectedRootId,
      selected: null,
      setSelectedRootId,
      setSelectedFolderPath,
      setSelectedFolders,
      setSelected,
      setCenterMode,
      setRootDeleteTarget,
      setError,
      refreshAll,
    }),
    setRootDeleteTarget,
    setError,
    refreshAll,
  };
}
