import { expect, test } from "./fixtures/safeTest";
import { setupMockApi } from "./fixtures/mockArchiveApi";

test("directory switching, counts, include/exclude and clear filters update gallery queries", async ({ page }) => {
  const state = await setupMockApi(page);
  await page.goto("/");
  await expect(page.locator(".asset-tile")).toHaveCount(4);

  await page.locator('button.folder-label[title="Day1"]').click();
  await expect(page.locator(".asset-tile")).toHaveCount(3);
  await expect.poll(() => state.assetUrls.some((url) => url.includes("folder_path=Day1"))).toBe(true);

  await page.locator(".facet-trigger").first().click();
  await page.locator(".facet-option", { hasText: "Sony A7" }).locator("button.include").click();
  await expect.poll(() => state.assetUrls.some((url) => url.includes("camera_model_include=Sony+A7"))).toBe(true);

  await page.locator(".facet-option", { hasText: "Sony A7" }).locator("button.exclude").click();
  await expect.poll(() => state.assetUrls.some((url) => url.includes("camera_model_exclude=Sony+A7"))).toBe(true);

  await page.locator(".facet-multiselect").nth(2).locator(".facet-trigger").click();
  await page.locator(".facet-multiselect").nth(2).locator(".facet-option", { hasText: "MP4" }).locator("button.include").click();
  await page.locator(".facet-multiselect").nth(2).locator(".facet-option", { hasText: "JPG" }).locator("button.exclude").click();
  await expect.poll(() => state.assetUrls.some((url) => url.includes("file_format_include=mp4"))).toBe(true);
  await expect.poll(() => state.assetUrls.some((url) => url.includes("file_format_exclude=jpg"))).toBe(true);

  await page.locator(".facet-clear").first().click();
  await expect
    .poll(() => state.assetUrls.at(-1) || "")
    .not.toContain("camera_model_include=Sony+A7");
  await expect
    .poll(() => state.assetUrls.at(-1) || "")
    .not.toContain("camera_model_exclude=Sony+A7");

  await page.locator(".facet-multiselect").nth(2).locator(".facet-clear").click();
  await expect.poll(() => state.assetUrls.at(-1) || "").not.toContain("file_format_include=mp4");
  await expect.poll(() => state.assetUrls.at(-1) || "").not.toContain("file_format_exclude=jpg");

  await page.locator('button.folder-label[title="Day2"]').click();
  await expect(page.locator(".asset-tile")).toHaveCount(1);
  await expect.poll(() => state.assetUrls.some((url) => url.includes("folder_path=Day2"))).toBe(true);

  await page.locator('button.folder-label[title="Day1"]').click();
  await page.locator('button.folder-label[title="Day2"]').click();
  await expect.poll(() => state.assetUrls.at(-1) || "").toContain("folder_path=Day2");
  await expect(page.locator(".asset-tile")).toHaveCount(1);
});
