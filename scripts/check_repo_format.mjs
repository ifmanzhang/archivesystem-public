import { readdir, readFile, stat } from "node:fs/promises";
import { join, resolve } from "node:path";

const root = resolve(new URL("..", import.meta.url).pathname.slice(1));
const scanRoots = [
  ".env.example",
  "README.md",
  "ARCHITECTURE_REFERENCE.md",
  ".gitattributes",
  "pyproject.toml",
  "conda-lock.yml",
  "conda-win-64.lock",
  "config",
  "backend/requirements.txt",
  "backend/requirements-dev.txt",
  "backend/requirements-windows.in",
  "backend/requirements-dev-windows.in",
  "backend/requirements-windows.lock.txt",
  "backend/requirements-dev-windows.lock.txt",
  "backend/app",
  "docs",
  "environment.yml",
  "tests",
  "scripts",
  "frontend/src",
  "frontend/package.json",
  "frontend/tsconfig.json",
  "src-tauri/src",
];
const sourceExtensions = new Set([
  ".css",
  ".example",
  ".in",
  ".js",
  ".json",
  ".lock",
  ".md",
  ".mjs",
  ".py",
  ".ps1",
  ".rs",
  ".ts",
  ".tsx",
  ".txt",
  ".gitattributes",
  ".yaml",
  ".yml",
]);
const skipDirectories = new Set(["__pycache__", "node_modules", "dist", "target"]);

const failures = [];

for (const entry of scanRoots) {
  await scan(join(root, entry));
}

if (failures.length) {
  for (const failure of failures) {
    console.error(failure);
  }
  process.exit(1);
}

console.log("repo format check passed");

async function scan(path) {
  const info = await stat(path);
  if (info.isDirectory()) {
    const name = path.split(/[\\/]/).at(-1);
    if (skipDirectories.has(name)) return;
    for (const child of await readdir(path)) {
      await scan(join(path, child));
    }
    return;
  }
  if (!sourceExtensions.has(extension(path))) return;
  const text = await readFile(path, "utf8");
  checkTrailingWhitespace(path, text);
  if (path.endsWith("README.md") || path.endsWith("ARCHITECTURE_REFERENCE.md") || path.endsWith("SECURITY.md")) {
    checkMojibake(path, text);
  }
  if (path.endsWith(".env.example")) {
    checkEnvExampleRuntimeFacts(path, text);
  }
  if (relative(path) === "README.md") {
    checkReadmeRuntimeFacts(path, text);
  }
  if (path.endsWith("SECURITY.md")) {
    checkSecurityRuntimeFacts(path, text);
  }
  if (path.endsWith("ARCHITECTURE_REFERENCE.md")) {
    checkArchitectureReferenceRuntimeFacts(path, text);
  }
  if (path.endsWith("backend/requirements.txt") || path.endsWith("backend\\requirements.txt")) {
    checkBackendRequirements(path, text);
  }
  if (path.endsWith("environment.yml")) {
    checkEnvironmentFile(path, text);
  }
  if (path.endsWith(".gitattributes")) {
    checkGitattributes(path, text);
  }
  if (path.endsWith("frontend/package.json") || path.endsWith("frontend\\package.json")) {
    checkFrontendPackage(path, text);
  }
  if (path.endsWith("scripts/windows/setup.ps1") || path.endsWith("scripts\\windows\\setup.ps1")) {
    checkWindowsSetupScript(path, text);
  }
  if (path.endsWith("backend/app/domains/video/luts/builtin/SOURCES.md") || path.endsWith("backend\\app\\domains\\video\\luts\\builtin\\SOURCES.md")) {
    checkBuiltinLutSources(path, text);
  }
}

function extension(path) {
  const file = path.split(/[\\/]/).at(-1) || "";
  const index = file.lastIndexOf(".");
  return index >= 0 ? file.slice(index) : "";
}

function relative(path) {
  return path.slice(root.length + 1).replaceAll("\\", "/");
}

function checkTrailingWhitespace(path, text) {
  text.split(/\r?\n/).forEach((line, index) => {
    if (/[ \t]+$/.test(line)) {
      failures.push(`${relative(path)}:${index + 1}: trailing whitespace`);
    }
  });
}

function checkMojibake(path, text) {
  if (/[�]|鏄|銆|绯|閫/.test(text)) {
    failures.push(`${relative(path)}: contains likely mojibake`);
  }
}

function checkReadmeRuntimeFacts(path, text) {
  if (text.includes("start.ps1 -NoUi")) {
    failures.push(`${relative(path)}: README references removed start.ps1 -NoUi option`);
  }
  for (const expected of [
    "http://127.0.0.1:8001/api/status",
    "http://127.0.0.1:8000/api/status",
    "archive_data\\run\\backend.log",
    "archive_data\\logs\\launcher.log",
  ]) {
    if (!text.includes(expected)) {
      failures.push(`${relative(path)}: missing runtime fact ${expected}`);
    }
  }
}

function checkEnvExampleRuntimeFacts(path, text) {
  for (const expected of [
    "ARCHIVE_QDRANT_COLLECTION=image_openclip_vit_bigG_14_laion2b_s39b_b160k_v1",
    "ARCHIVE_EMBEDDING_DIM=1280",
    "ARCHIVE_MODEL_ID=openclip_ViT-bigG-14_laion2b_s39b_b160k",
    "ARCHIVE_EMBEDDING_BACKEND=openclip",
    "ARCHIVE_OPENCLIP_AUTO_DOWNLOAD=1",
  ]) {
    if (!text.includes(expected)) {
      failures.push(`${relative(path)}: missing current runtime default ${expected}`);
    }
  }
}

function checkSecurityRuntimeFacts(path, text) {
  for (const expected of [
    "127.0.0.1:8001",
    "127.0.0.1:8000",
    "ARCHIVE_OPENCLIP_AUTO_DOWNLOAD=0",
  ]) {
    if (!text.includes(expected)) {
      failures.push(`${relative(path)}: missing security runtime fact ${expected}`);
    }
  }
}

function checkBackendRequirements(path, text) {
  if (text.includes("cryptography==")) {
    failures.push(`${relative(path)}: contains unused cryptography dependency`);
  }
  for (const expected of ["xxhash>=3.7.0", "blake3>=1.0.8"]) {
    if (!text.includes(expected)) {
      failures.push(`${relative(path)}: missing copy verification dependency ${expected}`);
    }
  }
}

function checkEnvironmentFile(path, text) {
  if (text.includes("cryptography=")) {
    failures.push(`${relative(path)}: contains unused cryptography dependency`);
  }
  if (!text.includes("Python application packages are resolved from the hashed backend pip locks")) {
    failures.push(`${relative(path)}: must document hashed backend pip lock ownership`);
  }
  if (!text.includes("Conda owns the Windows runtime and native command-line tools only")) {
    failures.push(`${relative(path)}: must document the Conda runtime-only ownership boundary`);
  }
  if (text.includes("  - pip:")) {
    failures.push(`${relative(path)}: must not duplicate Python app pip dependencies; use backend/requirements.txt`);
  }
  for (const appDependency of [
    "open_clip_torch",
    "huggingface-hub",
    "safetensors",
    "pillow-heif",
    "xxhash",
    "blake3",
    "scenedetect",
    "transnetv2-pytorch",
    "ruptures",
  ]) {
    if (text.includes(`- ${appDependency}`)) {
      failures.push(`${relative(path)}: duplicates app dependency ${appDependency}; use backend/requirements.txt`);
    }
  }
  for (const dependency of dependencyLines(text)) {
    const name = packageName(dependency);
    if (
      !name ||
      [
        "conda-forge",
        "nodefaults",
        "win-64",
        "python",
        "nodejs",
        "pip",
        "setuptools",
        "wheel",
        "packaging",
        "tzdata",
        "ffmpeg",
        "exiftool",
        "7zip",
      ].includes(name)
    ) {
      continue;
    }
    failures.push(`${relative(path)}: unexpected Conda Python package ${dependency}; use the backend pip lock inputs`);
  }
}

function dependencyLines(text) {
  return text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line.startsWith("- "))
    .map((line) => line.slice(2).trim());
}

function packageName(specifier) {
  const match = specifier.toLowerCase().match(/^([a-z0-9_.-]+)/);
  return match ? match[1] : "";
}

function checkFrontendPackage(path, text) {
  const pkg = JSON.parse(text);
  const dependencies = pkg.dependencies || {};
  const devDependencies = pkg.devDependencies || {};
  if (dependencies["@tauri-apps/plugin-dialog"] || devDependencies["@tauri-apps/plugin-dialog"]) {
    failures.push(`${relative(path)}: contains unused @tauri-apps/plugin-dialog dependency`);
  }
  for (const buildOnly of ["@tauri-apps/cli", "@types/react", "@types/react-dom", "@vitejs/plugin-react", "typescript", "vite"]) {
    if (dependencies[buildOnly]) {
      failures.push(`${relative(path)}: build-only dependency ${buildOnly} must be in devDependencies`);
    }
    if (!devDependencies[buildOnly]) {
      failures.push(`${relative(path)}: missing devDependency ${buildOnly}`);
    }
  }
}

function checkGitattributes(path, text) {
  for (const expected of [
    "* text=auto",
    "*.in text eol=lf",
    "*.lock text eol=lf",
    "*.py text eol=lf",
    "*.ts text eol=lf",
    "*.ps1 text eol=crlf",
    "*.db binary",
  ]) {
    if (!text.includes(expected)) {
      failures.push(`${relative(path)}: missing line-ending rule ${expected}`);
    }
  }
}

function checkArchitectureReferenceRuntimeFacts(path, text) {
  for (const expected of ["archive_data/", "models/", "tools/", "config/", "snapshots/"]) {
    if (!text.includes(expected)) {
      failures.push(`${relative(path)}: missing runtime directory ${expected}`);
    }
  }
  for (const stale of ["root compat `vector_store.py`", "显式 allowlist 的高风险兼容 facade"]) {
    if (text.includes(stale)) {
      failures.push(`${relative(path)}: contains stale root facade wording ${stale}`);
    }
  }
}

function checkWindowsSetupScript(path, text) {
  if (!text.includes('[string]$ExifToolVersion = "13.58"')) {
    failures.push(`${relative(path)}: ExifToolVersion must match environment.yml exiftool=13.58`);
  }
}

function checkBuiltinLutSources(path, text) {
  for (const expected of [
    "79F33E0DBA22F5E2E9710EF58C6CA3D331304A6DC2B66B5ED5047145ACC37A4D",
    "73578DEC18662D12C27C6BF7EA6584AE0E90AD4CA10E432EE7655AC776FB96DF",
    "CA8907D00573504B88D8BAEDBB43F417F8C408B65C8ED4BA062516BC626070DC",
    "not redistributed",
  ]) {
    if (!text.includes(expected)) {
      failures.push(`${relative(path)}: missing built-in LUT source fact ${expected}`);
    }
  }
}
