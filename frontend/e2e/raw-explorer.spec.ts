import { expect, test } from "./fixtures/safeTest";
import { setupMockApi } from "./fixtures/mockArchiveApi";

test("asset context menu can invoke reveal in explorer through Tauri mock", async ({ page }) => {
  await setupMockApi(page, { desktop: true });
  await page.goto("/");

  await page.locator('article.asset-tile:has(button[title="Day1/image-a.jpg"])').click({ button: "right" });
  await expect(page.locator(".explorer-context-menu")).toBeVisible();
  await page.locator(".explorer-context-menu button").first().click();

  await expect
    .poll(() => page.evaluate(() => ((window as Window & { __nativeCalls?: Array<{ cmd: string }> }).__nativeCalls || []).map((call) => call.cmd)))
    .toContain("reveal_asset_in_explorer");
});

test("RAW image loupe requests raw full decode preview and keeps fallback preview visible", async ({ page }) => {
  const state = await setupMockApi(page);
  await page.goto("/");

  const rawButton = page.locator('button.thumb-button[title="Day1/raw-file.arw"]');
  await rawButton.click();
  await rawButton.dblclick({ force: true });

  await expect(page.locator(".loupe-backdrop")).toBeVisible();
  await expect(page.locator(".loupe-status")).toContainText("RAW");
  await expect.poll(() => state.fullPreviewRequests.some((request) => request.assetId === "raw_1" && request.mode === "raw_full_decode")).toBe(true);
});

test("center grid and filmstrip keep asset selection in sync", async ({ page }) => {
  await setupMockApi(page);
  await page.goto("/");

  await page.locator('article.asset-tile:has(button[title="Day1/image-a.jpg"]) .thumb-button').click();
  await expect(page.locator('button.film-thumb.selected[title="Day1/image-a.jpg"]')).toBeVisible();

  await page.locator('button.film-thumb[title="Day1/raw-file.arw"]').click();
  await expect(page.locator('article.asset-tile.selected:has(button[title="Day1/raw-file.arw"])')).toBeVisible();
});

test("RAW image loupe keeps fallback preview inside the visible stage after rail resize", async ({ page }) => {
  await setupMockApi(page);
  await page.setViewportSize({ width: 1600, height: 1000 });
  await page.goto("/");

  const rawButton = page.locator('button.thumb-button[title="Day1/raw-file.arw"]');
  await rawButton.click();
  await rawButton.dblclick({ force: true });
  await expect(page.locator(".loupe-backdrop")).toBeVisible();

  async function expectLoupeImageInsideWrap() {
    await expect
      .poll(async () =>
        page.evaluate(() => {
          const wrap = document.querySelector(".loupe-image-wrap")?.getBoundingClientRect();
          const image = document.querySelector(".loupe-image")?.getBoundingClientRect();
          if (!wrap || !image) return false;
          return image.height <= wrap.height + 1 && image.width <= wrap.width + 1;
        }),
      )
      .toBe(true);
  }

  await expectLoupeImageInsideWrap();
  await page.locator(".filmstrip-collapse").click();
  await expectLoupeImageInsideWrap();
  await page.locator(".filmstrip-collapse").click();
  await expectLoupeImageInsideWrap();
  await page.locator(".rail-collapse-left").click();
  await expectLoupeImageInsideWrap();
  await page.locator(".rail-collapse-left").click();
  await expectLoupeImageInsideWrap();
  await page.locator(".rail-collapse-right").click();
  await expectLoupeImageInsideWrap();
  await page.locator(".rail-collapse-right").click();
  await expectLoupeImageInsideWrap();
});
