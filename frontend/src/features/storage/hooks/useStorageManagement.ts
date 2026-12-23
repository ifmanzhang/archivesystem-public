import { useCallback, useEffect, useState } from "react";
import { diagnosticsApi } from "../api/diagnostics";
import { storageApi } from "../api/storage";
import type {
  ArchivePackagePlan,
  ArchivePackageRestorePreflight,
  CleanupPlan,
  DiagnosticActionPlan,
  DiagnosticReport,
  DiagnosticReportSaveResult,
  StorageHealth,
  StorageSummary,
} from "../models";
import { runtime } from "../../../runtime";

export type UseStorageManagementOptions = {
  active: boolean;
  selectedRootId: string;
  selectedFolderPath: string;
  setError: (value: string) => void;
  onCleanupExecuted?: () => Promise<void>;
};

export function useStorageManagement({
  active,
  selectedRootId,
  selectedFolderPath,
  setError,
  onCleanupExecuted,
}: UseStorageManagementOptions) {
  const [storageSummary, setStorageSummary] = useState<StorageSummary | null>(null);
  const [storageHealth, setStorageHealth] = useState<StorageHealth | null>(null);
  const [cleanupTypes, setCleanupTypes] = useState<string[]>(["thumbnails"]);
  const [cleanupPlan, setCleanupPlan] = useState<CleanupPlan | null>(null);
  const [diagnosticReport, setDiagnosticReport] = useState<DiagnosticReport | null>(null);
  const [diagnosticPlan, setDiagnosticPlan] = useState<DiagnosticActionPlan | null>(null);
  const [diagnosticSelectedItemIds, setDiagnosticSelectedItemIds] = useState<string[]>([]);
  const [diagnosticSavedReport, setDiagnosticSavedReport] = useState<DiagnosticReportSaveResult | null>(null);
  const [diagnosticLoading, setDiagnosticLoading] = useState(false);
  const [diagnosticExecuting, setDiagnosticExecuting] = useState(false);
  const [desktopStatus, setDesktopStatus] = useState<Record<string, unknown> | null>(null);
  const [archivePackagePlan, setArchivePackagePlan] = useState<ArchivePackagePlan | null>(null);
  const [archivePackagePreflight, setArchivePackagePreflight] = useState<ArchivePackageRestorePreflight | null>(null);
  const [archivePackageLoading, setArchivePackageLoading] = useState(false);

  const refreshStorageSummary = useCallback(async () => {
    try {
      setStorageSummary(null);
      setStorageHealth(null);
      const scopedFolder = selectedRootId ? selectedFolderPath : "";
      const [summary, health] = await Promise.all([
        storageApi.storageSummary(selectedRootId || undefined, scopedFolder),
        storageApi.storageHealth(selectedRootId || undefined, scopedFolder),
      ]);
      setStorageSummary(summary);
      setStorageHealth(health);
    } catch (err) {
      setError(err instanceof Error ? err.message : "刷新数据管理摘要失败");
    }
  }, [selectedFolderPath, selectedRootId, setError]);

  function toggleCleanupType(type: string) {
    setCleanupPlan(null);
    setCleanupTypes((current) => {
      if (current.includes(type)) {
        const next = current.filter((item) => item !== type);
        return next.length ? next : current;
      }
      return [...current, type];
    });
  }

  const createCleanupPlan = useCallback(async () => {
    try {
      setError("");
      const plan = await storageApi.createCleanupPlan({
        root_id: selectedRootId || null,
        folder_path: selectedFolderPath || null,
        types: cleanupTypes,
      });
      setCleanupPlan(plan);
      await refreshStorageSummary();
    } catch (err) {
      setError(err instanceof Error ? err.message : "生成清理计划失败");
    }
  }, [cleanupTypes, refreshStorageSummary, selectedFolderPath, selectedRootId, setError]);

  const executeCleanupPlan = useCallback(async () => {
    if (!cleanupPlan) return;
    if (!window.confirm("确认执行清理？这只会删除 ArchiveSystem 派生数据，不会删除原始素材。")) return;
    try {
      setError("");
      const result = await storageApi.executeCleanupPlan({ plan_id: cleanupPlan.plan_id, plan_hash: cleanupPlan.plan_hash });
      setCleanupPlan(result);
      await refreshStorageSummary();
      await onCleanupExecuted?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "执行清理计划失败");
    }
  }, [cleanupPlan, onCleanupExecuted, refreshStorageSummary, setError]);

  const refreshDiagnostics = useCallback(async () => {
    try {
      setError("");
      setDiagnosticLoading(true);
      const [report, serviceStatus] = await Promise.all([
        diagnosticsApi.diagnostics(),
        runtime.serviceStatus().catch(() => null),
      ]);
      setDiagnosticReport(report);
      setDesktopStatus(serviceStatus ? (serviceStatus as unknown as Record<string, unknown>) : null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "刷新诊断报告失败");
    } finally {
      setDiagnosticLoading(false);
    }
  }, [setError]);

  const createDiagnosticPlan = useCallback(
    async (actionId: string) => {
      try {
        setError("");
        setDiagnosticLoading(true);
        await refreshDiagnostics();
        const payload =
          actionId === "cleanup_derived_data"
            ? {
                root_id: selectedRootId || null,
                folder_path: selectedFolderPath || null,
              }
            : actionId === "run_storage_maintenance"
              ? { vacuum: false }
              : {};
        const plan = await diagnosticsApi.createDiagnosticPlan(actionId, payload);
        setDiagnosticPlan(plan);
        setDiagnosticSelectedItemIds(defaultDiagnosticSelection(plan));
      } catch (err) {
        setError(err instanceof Error ? err.message : "生成诊断动作计划失败");
      } finally {
        setDiagnosticLoading(false);
      }
    },
    [refreshDiagnostics, selectedFolderPath, selectedRootId, setError],
  );

  const toggleDiagnosticPlanItem = useCallback((itemId: string, selected: boolean) => {
    setDiagnosticSelectedItemIds((current) => {
      if (selected) return current.includes(itemId) ? current : [...current, itemId];
      return current.filter((item) => item !== itemId);
    });
  }, []);

  const executeDiagnosticPlan = useCallback(async () => {
    if (!diagnosticPlan) return;
    if (diagnosticPlan.action_id === "reset_model_cache" && diagnosticSelectedItemIds.length === 0) {
      setError("请先勾选至少一个要重置的模型缓存项");
      return;
    }
    if (!window.confirm("确认执行该诊断计划？它只会处理派生数据、缓存或 Qdrant 孤儿 collection，不会删除原始素材。")) return;
    try {
      setError("");
      setDiagnosticExecuting(true);
      const result = await diagnosticsApi.executeDiagnosticPlan(diagnosticPlan.action_id, {
        plan_id: diagnosticPlan.plan_id,
        plan_hash: diagnosticPlan.plan_hash,
        selected_item_ids: diagnosticPlan.action_id === "reset_model_cache" ? diagnosticSelectedItemIds : null,
      });
      setDiagnosticPlan(result);
      setDiagnosticSelectedItemIds(defaultDiagnosticSelection(result));
      await refreshStorageSummary();
      await refreshDiagnostics();
      await onCleanupExecuted?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "执行诊断计划失败");
    } finally {
      setDiagnosticExecuting(false);
    }
  }, [diagnosticPlan, diagnosticSelectedItemIds, onCleanupExecuted, refreshDiagnostics, refreshStorageSummary, setError]);

  const saveDiagnosticReport = useCallback(async () => {
    try {
      setError("");
      const report = diagnosticReport || (await diagnosticsApi.diagnostics());
      const result = await diagnosticsApi.saveDiagnosticReport({ report, desktop_status: desktopStatus });
      setDiagnosticSavedReport(result);
      setDiagnosticReport({ ...report, report_path: result.report_path });
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存诊断报告失败");
    }
  }, [desktopStatus, diagnosticReport, setError]);

  const openDiagnosticReportsFolder = useCallback(async () => {
    try {
      await runtime.openReportsFolder();
    } catch (err) {
      setError(err instanceof Error ? err.message : "打开诊断报告目录失败");
    }
  }, [setError]);

  const createArchivePackagePlan = useCallback(async () => {
    try {
      setError("");
      setArchivePackageLoading(true);
      const plan = await storageApi.createArchivePackagePlan();
      setArchivePackagePlan(plan);
    } catch (err) {
      setError(err instanceof Error ? err.message : "生成导出计划失败");
    } finally {
      setArchivePackageLoading(false);
    }
  }, [setError]);

  const executeArchivePackagePlan = useCallback(async () => {
    if (!archivePackagePlan) return;
    if (!window.confirm("确认创建 7z 导出包？这只会读取数据库、缓存和向量，不会包含原始素材。")) return;
    try {
      setError("");
      setArchivePackageLoading(true);
      const result = await storageApi.executeArchivePackagePlan({
        plan_id: archivePackagePlan.plan_id,
        plan_hash: archivePackagePlan.plan_hash,
      });
      setArchivePackagePlan(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "创建导出包失败");
    } finally {
      setArchivePackageLoading(false);
    }
  }, [archivePackagePlan, setError]);

  const runArchivePackageRestorePreflight = useCallback(async (packagePath: string) => {
    try {
      setError("");
      setArchivePackageLoading(true);
      const result = await storageApi.archivePackageRestorePreflight({ package_path: packagePath });
      setArchivePackagePreflight(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "恢复前预检失败");
    } finally {
      setArchivePackageLoading(false);
    }
  }, [setError]);

  useEffect(() => {
    if (active) {
      void refreshStorageSummary();
      void refreshDiagnostics();
    }
  }, [active, refreshDiagnostics, refreshStorageSummary]);

  return {
    storageSummary,
    storageHealth,
    cleanupTypes,
    cleanupPlan,
    diagnosticReport,
    diagnosticPlan,
    diagnosticSelectedItemIds,
    diagnosticSavedReport,
    diagnosticLoading,
    diagnosticExecuting,
    desktopStatus,
    archivePackagePlan,
    archivePackagePreflight,
    archivePackageLoading,
    clearCleanupPlan: () => setCleanupPlan(null),
    clearDiagnosticPlan: () => {
      setDiagnosticPlan(null);
      setDiagnosticSelectedItemIds([]);
    },
    refreshStorageSummary,
    refreshDiagnostics,
    toggleCleanupType,
    createCleanupPlan,
    executeCleanupPlan,
    createDiagnosticPlan,
    toggleDiagnosticPlanItem,
    executeDiagnosticPlan,
    saveDiagnosticReport,
    openDiagnosticReportsFolder,
    createArchivePackagePlan,
    executeArchivePackagePlan,
    runArchivePackageRestorePreflight,
  };
}

export type StorageManagementController = ReturnType<typeof useStorageManagement>;

function defaultDiagnosticSelection(plan: DiagnosticActionPlan | null) {
  if (!plan || plan.action_id !== "reset_model_cache") return [];
  return (plan.matched_groups || [])
    .filter((group) => group.selectable !== false && group.selected !== false && group.item_id)
    .map((group) => String(group.item_id));
}
