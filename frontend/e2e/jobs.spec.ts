import { expect, test } from "./fixtures/safeTest";
import { setupMockApi } from "./fixtures/mockArchiveApi";

test("job progress pause and resume controls call backend commands", async ({ page }) => {
  const state = await setupMockApi(page, { withJob: true });
  await page.goto("/");
  await expect
    .poll(() => page.evaluate(() => ((window as Window & { __jobEventUrls?: string[] }).__jobEventUrls || []).some((url) => url.endsWith("/api/jobs/events"))))
    .toBe(true);
  await expect
    .poll(() => page.evaluate(() => ((window as Window & { __jobEventsDelivered?: { delivered: number } }).__jobEventsDelivered?.delivered || 0)))
    .toBeGreaterThan(0);
  await expect(page.locator(".job-progress-card")).toHaveCount(1);

  await page.locator(".job-progress-card .job-cancel-button").first().click();
  await expect.poll(() => state.pauseCalls).toBe(1);
  await page.locator(".job-progress-card .job-cancel-button").first().click();
  await expect.poll(() => state.resumeCalls).toBe(1);
});

test("job SSE can deliver repeated mocked updates without reconnecting to real backend", async ({ page }) => {
  await setupMockApi(page, { withJob: true, multiJobEvents: true });
  await page.goto("/");

  await expect
    .poll(() => page.evaluate(() => ((window as Window & { __jobEventsDelivered?: { delivered: number } }).__jobEventsDelivered?.delivered || 0)))
    .toBeGreaterThan(1);
  await expect(page.locator(".job-progress-card")).toContainText("5/10");
  await expect(page.locator(".job-progress-card")).toContainText("已暂停");
});
