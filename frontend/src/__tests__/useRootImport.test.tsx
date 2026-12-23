import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useRootImport } from "../hooks/useRootImport";
import { makeImportPreflightPlan } from "./componentTestFactories";

const apiMocks = vi.hoisted(() => ({
  createPlan: vi.fn(),
  executePlan: vi.fn(),
  addRoot: vi.fn(),
  rootTree: vi.fn(),
  pickDirectory: vi.fn(),
}));

vi.mock("../api", () => ({
  importPreflightApi: {
    createPlan: apiMocks.createPlan,
    executePlan: apiMocks.executePlan,
  },
  rootsApi: {
    addRoot: apiMocks.addRoot,
    rootTree: apiMocks.rootTree,
  },
  systemApi: {
    pickDirectory: apiMocks.pickDirectory,
  },
}));

vi.mock("../runtime", () => ({
  runtime: {
    pickDirectory: vi.fn(),
  },
}));

function renderImportHook() {
  return renderHook(() =>
    useRootImport({
      workspaceModule: "import",
      importSurface: "image",
      effectiveMediaTypes: ["image"],
      setError: vi.fn(),
      setPickerOpen: vi.fn(),
      refreshJobsOnly: vi.fn().mockResolvedValue(undefined),
      setRootTree: vi.fn(),
      setSelectedRootId: vi.fn(),
      setSelectedFolderPath: vi.fn(),
      setSelectedFolders: vi.fn(),
      setViewMode: vi.fn(),
      setCenterMode: vi.fn(),
    }),
  );
}

describe("useRootImport import preflight", () => {
  beforeEach(() => {
    for (const mock of Object.values(apiMocks)) mock.mockReset();
    apiMocks.createPlan.mockResolvedValue(makeImportPreflightPlan());
  });

  it("defaults JPG importing off and creates a preflight plan before importing", async () => {
    const { result } = renderImportHook();

    expect(result.current.includeJpegsOnImport).toBe(false);
    act(() => result.current.setRootPath("C:\\incoming"));
    await act(async () => {
      await result.current.addRoot();
    });

    expect(apiMocks.createPlan).toHaveBeenCalledWith({
      root_path: "C:\\incoming",
      media_types: ["image"],
      include_jpegs: false,
      dedupe_strategy: "fast",
    });
    expect(apiMocks.addRoot).not.toHaveBeenCalled();
    expect(result.current.importPlan?.plan_id).toBe("import-plan-1");
  });
});
