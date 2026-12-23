import { useEffect, useRef } from "react";
import type { DiagnosticActionPlan } from "../../models";
import { DiagnosticPlanEmpty, PlanImpactPanel } from "./PlanManagementPanels";

export function DiagnosticsTab({
  plan,
  planKey,
  selectedItemIds,
  onToggleItem,
}: {
  plan: DiagnosticActionPlan | null;
  planKey: string;
  selectedItemIds: string[];
  onToggleItem: (itemId: string, selected: boolean) => void;
}) {
  const panelRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!planKey) return;
    if (typeof panelRef.current?.scrollTo === "function") {
      panelRef.current.scrollTo({ top: 0, left: 0 });
    } else if (panelRef.current) {
      panelRef.current.scrollTop = 0;
      panelRef.current.scrollLeft = 0;
    }
  }, [planKey]);

  return (
    <div className="diagnostics-layout">
      <main className="diagnostic-center-panel" ref={panelRef}>
        {plan ? <PlanImpactPanel plan={plan} selectedItemIds={selectedItemIds} onToggleItem={onToggleItem} /> : <DiagnosticPlanEmpty />}
      </main>
    </div>
  );
}
