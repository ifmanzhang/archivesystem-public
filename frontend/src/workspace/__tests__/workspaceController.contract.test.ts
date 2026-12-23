import { describe, expectTypeOf, it } from "vitest";
import type { WorkspaceController } from "../useWorkspaceController";

type WorkspaceCapabilityKey = "layout" | "navigation" | "library" | "jobs" | "clusters" | "storage" | "copy" | "overlays";

type ForbiddenFlatControllerKey = Extract<
  "workspaceModule" | "selectedRootId" | "activeJobs" | "imageClusters" | "refreshStorageSummary" | "pickerOpen",
  keyof WorkspaceController
>;

describe("WorkspaceController capability contract", () => {
  it("exposes exactly the eight capability groups", () => {
    expectTypeOf<keyof WorkspaceController>().toEqualTypeOf<WorkspaceCapabilityKey>();
  });

  it("does not expose legacy flat controller fields", () => {
    expectTypeOf<ForbiddenFlatControllerKey>().toEqualTypeOf<never>();
  });
});
