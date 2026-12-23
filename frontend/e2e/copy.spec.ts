import { expect, test } from "./fixtures/safeTest";
import { setupMockApi } from "./fixtures/mockArchiveApi";

test("copy job pause and resume refresh mocked status", async ({ page }) => {
  const state = await setupMockApi(page, { withCopyJob: true });
  await page.goto("/");
  const copyModule = page.getByRole("button", { name: "拷贝", exact: true });
  await expect(copyModule).toBeVisible();
  await copyModule.click();

  await expect(page.locator(".copy-workspace")).toBeVisible();
  await expect.poll(() => state.copyJobsCalls).toBeGreaterThan(0);

  await page.locator(".copy-job-button").first().click();
  await expect(page.locator(".copy-progress-card")).toBeVisible();

  const pauseButton = page.locator(".copy-progress-card .copy-actions button").first();
  await expect(pauseButton).toBeEnabled();
  await pauseButton.click();
  await expect.poll(() => state.copyPauseCalls).toBe(1);

  const resumeButton = page.locator(".copy-progress-card .copy-actions button").nth(1);
  await expect(resumeButton).toBeEnabled();
  await resumeButton.click();
  await expect.poll(() => state.copyResumeCalls).toBe(1);

  const cancelButton = page.locator(".copy-progress-card .copy-actions button").nth(2);
  await expect(cancelButton).toBeEnabled();
  await cancelButton.click();
  await expect.poll(() => state.copyCancelCalls).toBe(1);
  await expect.poll(() => state.copyJobStatus).toBe("cancelled");
});
