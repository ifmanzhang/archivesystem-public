import { existsSync } from "node:fs";
import { createRequire } from "node:module";

const requireFromFrontend = createRequire(new URL("../frontend/package.json", import.meta.url));
const { chromium } = requireFromFrontend("playwright");
const executable = chromium.executablePath();

if (!existsSync(executable)) {
  console.error(`Playwright Chromium is not installed at ${executable}`);
  console.error("Run: npm --prefix frontend run test:install-browser");
  process.exit(1);
}

console.log(`Playwright Chromium ready: ${executable}`);
