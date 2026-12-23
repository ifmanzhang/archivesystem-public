import { expect, test } from "./fixtures/safeTest";
import { setupMockApi } from "./fixtures/mockArchiveApi";

test("video loupe range, LUT and playback controls are wired through native/runtime mocks", async ({ page }) => {
  const state = await setupMockApi(page, { desktop: true });
  await page.goto("/");
  await expect.poll(() => page.evaluate(() => "__TAURI_INTERNALS__" in window)).toBe(true);
  await expect(page.locator(".asset-tile")).toHaveCount(4);

  const videoButton = page.locator('button.thumb-button[title="Day2/clip.mp4"]');
  await videoButton.click();
  await videoButton.dblclick({ force: true });
  await expect(page.locator(".video-loupe")).toBeVisible();
  await expect(page.locator(".video-range-summary")).toContainText("IN");

  await page.locator(".video-lut-inline select").selectOption("mock.cube");
  await expect
    .poll(() => page.evaluate(() => ((window as Window & { __nativeCalls?: Array<{ cmd: string }> }).__nativeCalls || []).map((call) => call.cmd)))
    .toContain("native_player_set_lut");
  await expect.poll(() => state.lutSaveCalls).toBe(1);

  await page.locator(".video-seek-slider").evaluate((node) => {
    const input = node as HTMLInputElement;
    input.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true }));
    input.value = "9000";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
    input.dispatchEvent(new PointerEvent("pointerup", { bubbles: true }));
  });
  await page.locator(".video-transport-controls.primary button").nth(1).click();
  await page.locator(".video-transport-controls.primary button").nth(2).click();
  await expect
    .poll(() => page.evaluate(() => ((window as Window & { __nativeCalls?: Array<{ cmd: string }> }).__nativeCalls || []).map((call) => call.cmd)))
    .toEqual(expect.arrayContaining(["native_player_seek", "native_player_play", "native_player_pause"]));
});

test("video loupe surfaces native LUT failure status without real player access", async ({ page }) => {
  await setupMockApi(page, { desktop: true, nativeLutFailure: true });
  await page.goto("/");

  const videoButton = page.locator('button.thumb-button[title="Day2/clip.mp4"]');
  await videoButton.click();
  await videoButton.dblclick({ force: true });

  await expect(page.locator(".video-loupe")).toBeVisible();
  await expect(page.locator(".native-player-diagnostics")).toContainText("lut path: unavailable");
  await expect(page.locator(".native-player-diagnostics")).toContainText("No matching local LUT for this video");
  await expect
    .poll(() => page.evaluate(() => ((window as Window & { __nativeCalls?: Array<{ cmd: string }> }).__nativeCalls || []).map((call) => call.cmd)))
    .toContain("native_player_status");

  await page.locator(".video-lut-inline select").selectOption("__none__");
  await expect
    .poll(() => page.evaluate(() => ((window as Window & { __nativeCalls?: Array<{ cmd: string; args?: { enabled?: boolean } }> }).__nativeCalls || []).some((call) => call.cmd === "native_player_set_lut" && call.args?.enabled === false)))
    .toBe(true);
  await expect(page.locator(".native-player-diagnostics")).toContainText("lut path: available");
});
