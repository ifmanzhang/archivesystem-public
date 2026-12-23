import { copyFile, mkdir, mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { spawn } from "node:child_process";

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const frontendRoot = join(repoRoot, "frontend");
const generatedFile = join(frontendRoot, "src", "api", "generated", "openapi.ts");
const exportScript = join(repoRoot, "scripts", "export_openapi_schema.py");
const mode = process.argv[2] || "generate";

if (!new Set(["generate", "check"]).has(mode)) {
  console.error("Usage: node scripts/generate_frontend_api_types.mjs <generate|check>");
  process.exit(2);
}

const workDir = await mkdtemp(join(tmpdir(), "archivesystem-api-types-"));
try {
  const schemaFile = join(workDir, "openapi.json");
  const candidateFile = join(workDir, "openapi.ts");
  const cliFile = await resolveOpenApiTypescriptCli();
  const python = process.env.ARCHIVE_PYTHON || "python";

  await run(python, [exportScript, "--output", schemaFile], repoRoot);
  await run(process.execPath, [cliFile, schemaFile, "--output", candidateFile, "--alphabetize"], workDir);

  if (mode === "generate") {
    await mkdir(dirname(generatedFile), { recursive: true });
    await copyFile(candidateFile, generatedFile);
    console.log("generated frontend/src/api/generated/openapi.ts");
  } else {
    await assertByteForByteMatch(candidateFile, generatedFile);
    console.log("generated OpenAPI frontend types are up to date");
  }
} finally {
  await rm(workDir, { recursive: true, force: true });
}

async function resolveOpenApiTypescriptCli() {
  const frontendPackage = JSON.parse(await readFile(join(frontendRoot, "package.json"), "utf8"));
  const expectedVersion = frontendPackage.devDependencies?.["openapi-typescript"];
  if (!/^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/.test(expectedVersion || "")) {
    throw new Error("frontend/package.json must exact-pin openapi-typescript");
  }

  const packageFile = join(frontendRoot, "node_modules", "openapi-typescript", "package.json");
  let installedPackage;
  try {
    installedPackage = JSON.parse(await readFile(packageFile, "utf8"));
  } catch (error) {
    if (error?.code === "ENOENT") {
      throw new Error("openapi-typescript is not installed; run npm --prefix frontend ci");
    }
    throw error;
  }
  if (installedPackage.version !== expectedVersion) {
    throw new Error(
      `openapi-typescript version mismatch: package.json=${expectedVersion}, installed=${installedPackage.version}`,
    );
  }
  const bin =
    typeof installedPackage.bin === "string"
      ? installedPackage.bin
      : installedPackage.bin?.["openapi-typescript"];
  if (!bin) throw new Error("installed openapi-typescript package has no CLI entrypoint");
  return join(dirname(packageFile), bin);
}

async function assertByteForByteMatch(candidateFile, committedFile) {
  const candidate = await readFile(candidateFile);
  let committed;
  try {
    committed = await readFile(committedFile);
  } catch (error) {
    if (error?.code === "ENOENT") {
      throw new Error(
        "generated OpenAPI frontend types are missing; run npm --prefix frontend run api:types:generate",
      );
    }
    throw error;
  }
  if (!candidate.equals(committed)) {
    throw new Error(
      "generated OpenAPI frontend types are stale or manually edited; run npm --prefix frontend run api:types:generate",
    );
  }
}

function run(command, args, cwd) {
  return new Promise((resolveRun, rejectRun) => {
    const child = spawn(command, args, { cwd, stdio: "inherit", windowsHide: true });
    child.on("error", rejectRun);
    child.on("exit", (code, signal) => {
      if (code === 0) {
        resolveRun();
        return;
      }
      rejectRun(new Error(`${command} exited with ${signal ? `signal ${signal}` : `code ${code}`}`));
    });
  });
}
