import type { ImportPreflightGroup, ImportPreflightPlan } from "../types";

export const IMPORT_PREFLIGHT_CATEGORY_ORDER = ["new", "changed", "existing", "duplicate", "skipped"];

export function importPreflightGroupFor(plan: ImportPreflightPlan, category: string): ImportPreflightGroup {
  return (
    plan.groups.find((group) => group.category === category) || {
      category,
      label: category,
      items: 0,
      bytes: 0,
      will_import: false,
      requires_decision: false,
      samples: [],
    }
  );
}

export function defaultImportPreflightCategory(plan: ImportPreflightPlan) {
  return IMPORT_PREFLIGHT_CATEGORY_ORDER.find((category) => importPreflightGroupFor(plan, category).items > 0) || "new";
}

export function formatImportPreflightCount(value: number | null | undefined) {
  return (value || 0).toLocaleString();
}
