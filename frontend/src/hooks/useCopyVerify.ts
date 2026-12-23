import { useCallback, useEffect, useState } from "react";
import { copyApi, systemApi } from "../api";
import { runtime } from "../runtime";
import type { CopyJob } from "../types";

export function useCopyVerify({
  active,
  setError,
}: {
  active: boolean;
  setError: (value: string) => void;
}) {
  const [copySourcePaths, setCopySourcePaths] = useState<string[]>([]);
  const [copyDestinationPaths, setCopyDestinationPaths] = useState<string[]>([]);
  const [copyAlgorithm, setCopyAlgorithm] = useState("xxhash64");
  const [copyJobs, setCopyJobs] = useState<CopyJob[]>([]);
  const [selectedCopyJobId, setSelectedCopyJobId] = useState("");
  const [selectedCopyJob, setSelectedCopyJob] = useState<CopyJob | null>(null);
  const [copyBusy, setCopyBusy] = useState(false);

  const pickCopyFolders = useCallback(
    async (currentValue: string) => {
      setError("");
      try {
        const desktopMultiResult = await runtime.pickDirectories(currentValue || null);
        if (desktopMultiResult?.paths?.length) return desktopMultiResult.paths;
        const desktopResult = await runtime.pickDirectory(currentValue || null);
        if (desktopResult?.path) return [desktopResult.path];
        const result = await systemApi.pickDirectory(currentValue || null);
        return result.path ? [result.path] : [];
      } catch (err) {
        setError(err instanceof Error ? err.message : "目录选择失败");
        return [];
      }
    },
    [setError],
  );

  const addUniquePath = useCallback((paths: string[], nextPath: string) => {
    const normalized = nextPath.trim();
    if (!normalized) return paths;
    return paths.some((path) => path.toLowerCase() === normalized.toLowerCase()) ? paths : [...paths, normalized];
  }, []);

  const addUniquePaths = useCallback(
    (paths: string[], nextPaths: string[]) => nextPaths.reduce((currentPaths, nextPath) => addUniquePath(currentPaths, nextPath), paths),
    [addUniquePath],
  );

  const chooseCopyFolder = useCallback(
    async (setter: (value: string) => void, currentValue: string) => {
      const picked = await pickCopyFolders(currentValue);
      if (picked[0]) setter(picked[0]);
    },
    [pickCopyFolders],
  );

  const addCopySourceFolder = useCallback(async () => {
    const picked = await pickCopyFolders(copySourcePaths.at(-1) || "");
    if (picked.length) setCopySourcePaths((paths) => addUniquePaths(paths, picked));
  }, [addUniquePaths, copySourcePaths, pickCopyFolders]);

  const addCopyDestinationFolder = useCallback(async () => {
    const picked = await pickCopyFolders(copyDestinationPaths.at(-1) || "");
    if (picked.length) setCopyDestinationPaths((paths) => addUniquePaths(paths, picked));
  }, [addUniquePaths, copyDestinationPaths, pickCopyFolders]);

  const removeCopySourcePath = useCallback((pathToRemove: string) => {
    setCopySourcePaths((paths) => paths.filter((path) => path !== pathToRemove));
  }, []);

  const removeCopyDestinationPath = useCallback((pathToRemove: string) => {
    setCopyDestinationPaths((paths) => paths.filter((path) => path !== pathToRemove));
  }, []);

  const setCopySourcePath = useCallback((value: string) => {
    setCopySourcePaths(value.trim() ? [value.trim()] : []);
  }, []);

  const setCopyDestinationPath = useCallback((value: string) => {
    setCopyDestinationPaths(value.trim() ? [value.trim()] : []);
  }, []);

  const refreshCopyJobs = useCallback(
    async (jobId: string | null = selectedCopyJobId) => {
      try {
        const jobs = await copyApi.copyJobs();
        setCopyJobs(jobs);
        if (jobId) {
          setSelectedCopyJobId(jobId);
          setSelectedCopyJob(await copyApi.copyJob(jobId));
        } else {
          setSelectedCopyJobId("");
          setSelectedCopyJob(null);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "拷贝校验任务刷新失败");
      }
    },
    [selectedCopyJobId, setError],
  );

  const createCopyJob = useCallback(async () => {
    setCopyBusy(true);
    setError("");
    try {
      const job = await copyApi.createCopyJob({
        source_paths: copySourcePaths,
        destination_paths: copyDestinationPaths,
        algorithm: copyAlgorithm,
        copy_concurrency: 1,
        verify_concurrency: 1,
      });
      const createdJobs = Array.isArray(job) ? job : [job];
      await refreshCopyJobs(createdJobs[0]?.job_id || null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "拷贝校验任务创建失败");
    } finally {
      setCopyBusy(false);
    }
  }, [copyAlgorithm, copyDestinationPaths, copySourcePaths, refreshCopyJobs, setError]);

  const controlCopyJob = useCallback(
    async (action: "pause" | "resume" | "cancel") => {
      if (!selectedCopyJobId) return;
      if (action === "resume" && !["pausing", "paused"].includes(selectedCopyJob?.status || "")) return;
      try {
        if (action === "pause") await copyApi.pauseCopyJob(selectedCopyJobId);
        if (action === "resume") await copyApi.resumeCopyJob(selectedCopyJobId);
        if (action === "cancel") await copyApi.cancelCopyJob(selectedCopyJobId);
        await refreshCopyJobs(selectedCopyJobId);
      } catch (err) {
        setError(err instanceof Error ? err.message : "任务控制失败");
      }
    },
    [refreshCopyJobs, selectedCopyJob, selectedCopyJobId, setError],
  );

  useEffect(() => {
    if (!active) return;
    void refreshCopyJobs(selectedCopyJobId || null);
    const timer = window.setInterval(() => void refreshCopyJobs(selectedCopyJobId || null), 1500);
    return () => window.clearInterval(timer);
  }, [active, refreshCopyJobs, selectedCopyJobId]);

  return {
    copySourcePath: copySourcePaths[0] || "",
    copySourcePaths,
    setCopySourcePath,
    setCopySourcePaths,
    addCopySourceFolder,
    removeCopySourcePath,
    copyDestinationPath: copyDestinationPaths[0] || "",
    copyDestinationPaths,
    setCopyDestinationPath,
    setCopyDestinationPaths,
    addCopyDestinationFolder,
    removeCopyDestinationPath,
    copyAlgorithm,
    setCopyAlgorithm,
    copyJobs,
    selectedCopyJobId,
    selectedCopyJob,
    copyBusy,
    chooseCopyFolder,
    refreshCopyJobs,
    createCopyJob,
    controlCopyJob,
  };
}
