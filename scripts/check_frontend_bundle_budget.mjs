import { readdir, readFile, stat } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = resolve(fileURLToPath(new URL("..", import.meta.url)));
const distRoot = resolve(repoRoot, "frontend/dist");
const assetsRoot = resolve(distRoot, "assets");
const manifestPath = resolve(distRoot, ".vite/manifest.json");

// Budgets use raw bytes so CI and local builds make the same decision.
const budgets = Object.freeze({
  anyJavaScriptChunk: 500_000,
  imageClusterPresentationChunk: 150_000,
  storagePresentationChunk: 150_000,
});

const presentationBudgets = [
  {
    label: "image-cluster",
    maximumBytes: budgets.imageClusterPresentationChunk,
    matchesSource: isImageClusterPresentationSource,
  },
  {
    label: "storage",
    maximumBytes: budgets.storagePresentationChunk,
    matchesSource: isStoragePresentationSource,
  },
];

try {
  const chunks = await javascriptChunks(assetsRoot);
  if (!chunks.length) {
    throw new Error(`no JavaScript chunks found under ${displayPath(assetsRoot)}; run the frontend build first`);
  }

  let manifestText;
  try {
    manifestText = await readFile(manifestPath, "utf8");
  } catch (error) {
    if (error && typeof error === "object" && "code" in error && error.code === "ENOENT") {
      throw new Error(`missing ${displayPath(manifestPath)}; run the frontend build before checking its budget`);
    }
    throw error;
  }
  const manifest = JSON.parse(manifestText);
  const failures = [];
  for (const chunk of chunks) {
    if (chunk.bytes > budgets.anyJavaScriptChunk) {
      failures.push(
        `${displayPath(chunk.path)} is ${formatBytes(chunk.bytes)}; maximum JavaScript chunk is ${formatBytes(budgets.anyJavaScriptChunk)}`,
      );
    }
  }

  const presentationChunks = [];
  for (const presentationBudget of presentationBudgets) {
    const presentationEntries = Object.entries(manifest).filter(([key, entry]) =>
      presentationBudget.matchesSource(entry.src ?? key),
    );
    if (presentationEntries.length !== 1) {
      failures.push(
        `${displayPath(manifestPath)} must contain exactly one ${presentationBudget.label} presentation source; found ${presentationEntries.length}`,
      );
    }
    for (const [source, entry] of presentationEntries) {
      if (!entry.isDynamicEntry) {
        failures.push(`${source} is not emitted as a dynamic entry; ${presentationBudget.label} presentation must remain lazy`);
      }
      if (typeof entry.file !== "string") {
        failures.push(`${source} has no JavaScript output in the Vite manifest`);
        continue;
      }
      const path = resolve(distRoot, entry.file);
      let info;
      try {
        info = await stat(path);
      } catch {
        failures.push(`${source} points to missing output ${displayPath(path)}`);
        continue;
      }
      presentationChunks.push({
        label: presentationBudget.label,
        path,
        bytes: info.size,
        maximumBytes: presentationBudget.maximumBytes,
      });
      if (info.size > presentationBudget.maximumBytes) {
        failures.push(
          `${displayPath(path)} is ${formatBytes(info.size)}; ${presentationBudget.label} presentation maximum is ${formatBytes(presentationBudget.maximumBytes)}`,
        );
      }
    }
  }

  if (failures.length) {
    for (const failure of failures) {
      console.error(`frontend bundle budget failed: ${failure}`);
    }
    process.exitCode = 1;
  } else {
    const largest = chunks.reduce((current, chunk) => (chunk.bytes > current.bytes ? chunk : current));
    console.log("frontend bundle budget check passed");
    console.log(
      `largest JavaScript chunk: ${displayPath(largest.path)} (${formatBytes(largest.bytes)} / ${formatBytes(budgets.anyJavaScriptChunk)})`,
    );
    for (const chunk of presentationChunks) {
      console.log(
        `${chunk.label} presentation chunk: ${displayPath(chunk.path)} (${formatBytes(chunk.bytes)} / ${formatBytes(chunk.maximumBytes)})`,
      );
    }
  }
} catch (error) {
  console.error(`frontend bundle budget failed: ${error instanceof Error ? error.message : String(error)}`);
  process.exitCode = 1;
}

async function javascriptChunks(directory) {
  const chunks = [];
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const path = resolve(directory, entry.name);
    if (entry.isDirectory()) {
      chunks.push(...(await javascriptChunks(path)));
    } else if (entry.isFile() && entry.name.endsWith(".js")) {
      chunks.push({ path, bytes: (await stat(path)).size });
    }
  }
  return chunks;
}

function isImageClusterPresentationSource(source) {
  return /(?:^|\/)src\/features\/image-clusters\/presentation\.(?:tsx?|jsx?)$/.test(source.replaceAll("\\", "/"));
}

function isStoragePresentationSource(source) {
  return /(?:^|\/)src\/features\/storage\/presentation\.(?:tsx?|jsx?)$/.test(source.replaceAll("\\", "/"));
}

function displayPath(path) {
  return path.startsWith(`${repoRoot}\\`) || path.startsWith(`${repoRoot}/`)
    ? path.slice(repoRoot.length + 1).replaceAll("\\", "/")
    : path.replaceAll("\\", "/");
}

function formatBytes(bytes) {
  return `${bytes.toLocaleString("en-US")} bytes`;
}
