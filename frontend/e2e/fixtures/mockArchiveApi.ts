import type { Page } from "@playwright/test";
import { installNativeAndBrowserMocks } from "./nativeMock";
import { createMockState, type MockOptions } from "./mockState";
import { routeMock } from "./routeHandlers";

export type { MockOptions, MockState } from "./mockState";
export { allAssets, asset } from "./mockAssets";
export { routeMock } from "./routeHandlers";

export async function setupMockApi(page: Page, options: MockOptions = {}) {
  const state = createMockState(options);
  await installNativeAndBrowserMocks(page, options);
  await page.route("**/*", async (route) => routeMock(route, state));
  return state;
}
