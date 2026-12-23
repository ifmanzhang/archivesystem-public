import { useState } from "react";
import { importPreflightApi, rootsApi, systemApi } from "../api";
import { runtime } from "../runtime";
import type { ImportPreflightPlan, LibraryRootTree } from "../types";
import type { ImportSurface, MediaWorkspaceModule } from "./useGalleryFilters";
import type { CenterMode } from "./useWorkspaceNavigation";

type ViewMode = "browse" | "search";

export function useRootImport({
  workspaceModule,
  importSurface,
  effectiveMediaTypes,
  setError,
  setPickerOpen,
  refreshJobsOnly,
  setRootTree,
  setSelectedRootId,
  setSelectedFolderPath,
  setSelectedFolders,
  setViewMode,
  setCenterMode,
}: {
  workspaceModule: MediaWorkspaceModule;
  importSurface: ImportSurface;
  effectiveMediaTypes: string[];
  setError: (value: string) => void;
  setPickerOpen: (value: boolean) => void;
  refreshJobsOnly: () => Promise<void>;
  setRootTree: (roots: LibraryRootTree[]) => void;
  setSelectedRootId: (value: string) => void;
  setSelectedFolderPath: (value: string) => void;
  setSelectedFolders: (value: { root_id: string; folder_path: string }[]) => void;
  setViewMode: (value: ViewMode) => void;
  setCenterMode: (value: CenterMode) => void;
}) {
  const [rootPath, setRootPath] = useState("");
  const [includeJpegsOnImport, setIncludeJpegsOnImport] = useState(false);
  const [pickingFolder, setPickingFolder] = useState(false);
  const [importPlan, setImportPlan] = useState<ImportPreflightPlan | null>(null);
  const [importPlanLoading, setImportPlanLoading] = useState(false);
  const [importExecuting, setImportExecuting] = useState(false);
  const [updateChangedFiles, setUpdateChangedFiles] = useState<boolean | null>(null);

  function currentMediaTypes() {
    if (workspaceModule === "import" && importSurface === "image") return ["image"];
    if (workspaceModule === "import" && importSurface === "video") return ["video"];
    return effectiveMediaTypes;
  }

  async function addRoot() {
    if (!rootPath.trim()) return;
    setImportPlanLoading(true);
    setError("");
    try {
      const plan = await importPreflightApi.createPlan({
        root_path: rootPath.trim(),
        media_types: currentMediaTypes(),
        include_jpegs: workspaceModule === "import" && importSurface === "image" ? includeJpegsOnImport : true,
        dedupe_strategy: "fast",
      });
      setImportPlan(plan);
      setUpdateChangedFiles((plan.totals.changed_items || 0) > 0 ? null : false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "生成导入预检失败");
    } finally {
      setImportPlanLoading(false);
    }
  }

  async function executeImportPlan() {
    if (!importPlan || updateChangedFiles === null) return;
    setImportExecuting(true);
    setError("");
    try {
      const result = await importPreflightApi.executePlan({
        plan_id: importPlan.plan_id,
        plan_hash: importPlan.plan_hash,
        update_changed_files: updateChangedFiles,
      });
      if (result.root_id) {
        setSelectedRootId(result.root_id);
        setSelectedFolderPath("");
        setSelectedFolders([{ root_id: result.root_id, folder_path: "" }]);
      }
      setViewMode("browse");
      setCenterMode("grid");
      const [nextRoots] = await Promise.all([rootsApi.rootTree(effectiveMediaTypes), refreshJobsOnly()]);
      setRootTree(nextRoots);
      setImportPlan({ ...importPlan, status: result.status });
      if (result.queued) setRootPath("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "执行导入预检失败");
    } finally {
      setImportExecuting(false);
    }
  }

  function clearImportPlan() {
    setImportPlan(null);
    setUpdateChangedFiles(null);
  }

  async function chooseWindowsFolder() {
    setPickingFolder(true);
    setError("");
    try {
      const desktopResult = await runtime.pickDirectory(rootPath.trim() || null);
      if (desktopResult?.path) {
        setRootPath(desktopResult.path);
        clearImportPlan();
        return;
      }
      const result = await systemApi.pickDirectory(rootPath.trim() || null);
      if (result.path) {
        setRootPath(result.path);
        clearImportPlan();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "系统文件夹选择器不可用，请手动输入路径");
      setPickerOpen(true);
    } finally {
      setPickingFolder(false);
    }
  }

  return {
    rootPath,
    setRootPath: (value: string) => {
      setRootPath(value);
      clearImportPlan();
    },
    includeJpegsOnImport,
    setIncludeJpegsOnImport: (value: boolean) => {
      setIncludeJpegsOnImport(value);
      clearImportPlan();
    },
    pickingFolder,
    importPlan,
    importPlanLoading,
    importExecuting,
    updateChangedFiles,
    setUpdateChangedFiles,
    addRoot,
    executeImportPlan,
    clearImportPlan,
    chooseWindowsFolder,
  };
}
