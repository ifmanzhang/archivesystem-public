import { describe, expect, it } from "vitest";
import { defaultImportPreflightCategory, formatImportPreflightCount, importPreflightGroupFor } from "../components/importPreflightViewModel";
import { makeImportPreflightPlan } from "./componentTestFactories";

describe("importPreflightViewModel", () => {
  it("selects the first non-empty preflight category in display order", () => {
    const plan = makeImportPreflightPlan({
      groups: [
        { category: "duplicate", label: "Duplicate", items: 2, bytes: 200, will_import: false, requires_decision: false, samples: [] },
        { category: "changed", label: "Changed", items: 1, bytes: 100, will_import: true, requires_decision: true, samples: [] },
      ],
    });

    expect(defaultImportPreflightCategory(plan)).toBe("changed");
  });

  it("returns a zero-count group for missing categories", () => {
    const plan = makeImportPreflightPlan({ groups: [] });
    const group = importPreflightGroupFor(plan, "new");

    expect(group).toMatchObject({ category: "new", label: "new", items: 0, bytes: 0, samples: [] });
    expect(defaultImportPreflightCategory(plan)).toBe("new");
    expect(formatImportPreflightCount(undefined)).toBe("0");
  });
});
