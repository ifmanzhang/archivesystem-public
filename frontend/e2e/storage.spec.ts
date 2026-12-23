import { expect, test, type Page } from "./fixtures/safeTest";
import { setupMockApi } from "./fixtures/mockArchiveApi";

test("storage cleanup plan and execute refresh mocked summary state", async ({ page }) => {
  const state = await setupMockApi(page);
  await openStorageWorkspace(page);
  await expect(page.locator(".storage-workspace")).toBeVisible();
  await page.locator(".storage-tabs button").filter({ hasText: "清理" }).click();

  await page.locator(".storage-cleanup-panel .storage-actions button").first().click();
  await expect.poll(() => state.cleanupPlanCalls).toBe(1);
  await expect(page.locator(".cleanup-plan-card")).toBeVisible();

  await expect(page.locator(".storage-cleanup-panel .storage-actions button").nth(1)).toBeEnabled();
  await page.locator(".storage-cleanup-panel .storage-actions button").nth(1).click();
  await expect.poll(() => state.cleanupExecuteCalls).toBe(1);
  await expect.poll(() => state.storageSummaryCalls).toBeGreaterThan(1);
  await expect.poll(() => state.storageHealthCalls).toBeGreaterThan(1);
  await page.locator(".storage-tabs button").filter({ hasText: "概览" }).click();
  await expect(page.locator(".storage-health-panel")).toContainText("3");
});

test("warns when video proxy cache is over 10GB and clears after cleanup", async ({ page }) => {
  const state = await setupMockApi(page, { largeVideoProxyCache: true });
  await page.goto("/");

  const warning = page.locator(".video-proxy-cache-warning");
  await expect(warning).toContainText("视频代理缓存已超过 10GB");
  await warning.getByRole("button", { name: "去数据管理" }).click();
  await expect(page.locator(".storage-workspace")).toBeVisible();
  await page.locator(".storage-tabs button").filter({ hasText: "清理" }).click();

  await page.locator(".storage-cleanup-panel .storage-actions button").first().click();
  await page.locator(".storage-cleanup-panel .storage-actions button").nth(1).click();
  await expect.poll(() => state.cleanupExecuteCalls).toBe(1);
  await expect(warning).toBeHidden();
});

test("failure workbench retries only actionable items and resolves selected failures", async ({ page }) => {
  const state = await setupMockApi(page, { withFailures: true });
  await openStorageWorkspace(page);
  await page.locator(".storage-tabs button").filter({ hasText: "失败" }).click();

  await expect(page.locator(".failure-workbench")).toBeVisible();
  await expect(page.locator(".failure-job-row")).toHaveCount(1);
  await expect(page.locator(".failure-item-row")).toHaveCount(4);

  const rows = page.locator(".failure-item-row");
  await rows.nth(1).locator("input").check();
  await expect(page.locator(".failure-actions button").nth(2)).toBeEnabled();
  await page.locator(".failure-actions button").nth(2).click();
  await expect.poll(() => state.runtimeResolveCalls).toBe(1);
  await expect.poll(() => state.failureItems.find((item) => item.item_id === "fail_blocked_1")?.status).toBe("resolved");

  await rows.nth(0).locator("input").check();
  await rows.nth(1).locator("input").check();
  await rows.nth(2).locator("input").check();
  await rows.nth(3).locator("input").check();
  await expect(page.locator(".failure-actions button").nth(1)).toBeEnabled();
  await page.locator(".failure-actions button").nth(1).click();

  await expect.poll(() => state.runtimeRetryCalls).toBe(1);
  await expect.poll(() => state.lastRuntimeRetryPayload?.item_ids?.join(",")).toBe("fail_retry_1,fail_cancelled_1");
});

async function openStorageWorkspace(page: Page) {
  await page.goto("/");
  const managementModule = page.getByRole("button", { name: "管理", exact: true });
  await expect(managementModule).toBeVisible();
  await managementModule.click();
}
