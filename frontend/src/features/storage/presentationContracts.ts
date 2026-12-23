import type {
  ArchivePackagePlan,
  ArchivePackageRestorePreflight,
  CleanupPlan,
  DiagnosticActionPlan,
  DiagnosticReport,
  DiagnosticReportSaveResult,
  StorageHealth,
  StorageSummary,
} from "./models";
import type { StorageManagementController } from "./hooks/useStorageManagement";

export type StorageRootOption = {
  root_id: string;
  display_name: string;
};

export type StorageManagementWorkspaceProps = {
  roots: StorageRootOption[];
  selectedRootId: string;
  selectedFolderPath: string;
  cleanupTypes: string[];
  summary: StorageSummary | null;
  health: StorageHealth | null;
  plan: CleanupPlan | null;
  diagnosticReport: DiagnosticReport | null;
  diagnosticPlan: DiagnosticActionPlan | null;
  diagnosticSelectedItemIds: string[];
  archivePackagePlan: ArchivePackagePlan | null;
  archivePackagePreflight: ArchivePackageRestorePreflight | null;
  archivePackageLoading: boolean;
  onRootChange: (rootId: string) => void;
  onFolderChange: (folderPath: string) => void;
  onToggleType: (type: string) => void;
  onRefresh: () => void;
  onPlan: () => void;
  onExecute: () => void;
  onToggleDiagnosticItem: (itemId: string, selected: boolean) => void;
  onCreateArchivePackagePlan: () => void;
  onExecuteArchivePackagePlan: () => void;
  onRestorePreflight: (packagePath: string) => void;
  onError: (message: string) => void;
};

export type StorageSidebarProps = {
  diagnosticReport: DiagnosticReport | null;
  diagnosticSavedReport: DiagnosticReportSaveResult | null;
  diagnosticLoading: boolean;
  desktopStatus: Record<string, unknown> | null;
  onRefreshDiagnostics: () => void;
  onDiagnosticPlan: (actionId: string) => void;
  onSaveDiagnosticReport: () => void;
  onOpenDiagnosticReports: () => void;
};

export type StorageRightRailSummaryProps = {
  storage: StorageManagementController;
};
