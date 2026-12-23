import { test as base } from "@playwright/test";

export { expect, type Page } from "@playwright/test";

export const test = base.extend({
  page: async ({ page }, use) => {
    const unmockedApiRequests: string[] = [];

    // Registered before each test's mock handler. Playwright evaluates matching
    // routes in reverse registration order; routeMock fulfills known local API
    // calls and falls back here for unknown paths or hosts.
    await page.route("**/api/**", async (route) => {
      unmockedApiRequests.push(route.request().url());
      await route.abort("blockedbyclient");
    });

    try {
      await use(page);
    } finally {
      // Close while both the mock handler and this guard are still installed;
      // otherwise React polling can race Playwright's route teardown and reach
      // the Vite proxy after a test body has finished.
      if (!page.isClosed()) {
        await page.close();
      }
    }

    if (unmockedApiRequests.length) {
      throw new Error(
        `Browser test attempted unmocked local API requests:\n${unmockedApiRequests.join("\n")}`,
      );
    }
  },
});
