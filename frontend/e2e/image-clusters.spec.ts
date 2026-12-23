import { expect, test } from "./fixtures/safeTest";
import { setupMockApi } from "./fixtures/mockArchiveApi";
import { mockImageClusterJobId, mockImageClusterResult } from "./fixtures/mockImageClusters";

test("uses the hybrid canvas strategy for a dense three-dimensional result", async ({ page }) => {
  await setupMockApi(page, { withImageClusters: true });
  const representative = mockImageClusterResult.map_nodes[0];
  const member = mockImageClusterResult.map_nodes[1];
  const denseMembers = Array.from({ length: 1000 }, (_value, index) => ({
    ...member,
    asset_id: `dense-member-${index}`,
    asset: index === 0 ? member.asset : null,
    x: 0.08 + ((index % 25) / 25) * 0.82,
    y: 0.08 + ((Math.floor(index / 25) % 20) / 20) * 0.82,
    z: 0.08 + ((index % 17) / 17) * 0.82,
  }));
  const denseResult = {
    ...mockImageClusterResult,
    job: {
      ...mockImageClusterResult.job,
      total_images: 1001,
      vector_images: 1001,
      missing_vectors: 0,
      clustered_images: 1001,
    },
    total_images: 1001,
    vector_images: 1001,
    missing_vectors: 0,
    clustered_images: 1001,
    map_layout: { ...mockImageClusterResult.map_layout, point_count: 1001 },
    map_nodes: [representative, ...denseMembers],
    clusters: [{ ...mockImageClusterResult.clusters[0], size: 1001 }],
  };
  await page.route(`**/api/image-clusters/jobs/${mockImageClusterJobId}`, async (route) => {
    if (route.request().method() !== "GET") {
      await route.fallback();
      return;
    }
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(denseResult) });
  });

  await page.goto("/");
  await page.locator("button.root-label").click();
  await page.getByRole("navigation", { name: "图库工作区" }).getByRole("button", { name: "聚类整理" }).click();
  await page.getByRole("dialog", { name: "缺向量处理" }).getByRole("button", { name: "跳过缺失模型" }).click();

  const scene = page.getByRole("region", { name: "三维聚类空间" });
  const canvas = scene.getByTestId("cluster-scene-point-canvas");
  await expect(canvas).toBeVisible();
  await expect(canvas).toHaveAttribute("data-node-count", "899");
  await expect(scene).toContainText("当前显示 900 / 1,001 个节点");
  await expect(scene.locator(".cluster-scene-node-layer")).toHaveAttribute("data-render-strategy", "hybrid-canvas");
  await expect(scene.locator(".cluster-scene-node")).toHaveCount(1);
  await expect(scene.locator(".cluster-scene-node.representative")).toBeVisible();
});

test("creates a cluster run and keeps cluster-to-loupe navigation reversible", async ({ page }) => {
  const state = await setupMockApi(page, { withImageClusters: true });
  await page.goto("/");
  await expect(page.locator(".asset-tile")).toHaveCount(4);
  await page.locator("button.root-label").click();

  const libraryWorkspace = page.getByRole("navigation", { name: "图库工作区" });
  const openClusters = libraryWorkspace.getByRole("button", { name: "聚类整理" });
  await expect(openClusters).toBeEnabled();
  await openClusters.click();

  const missingVectorDialog = page.getByRole("dialog", { name: "缺向量处理" });
  await expect(missingVectorDialog).toContainText("1 张图片缺少");
  expect(state.imageClusterCreateCalls).toBe(0);
  await missingVectorDialog.getByRole("button", { name: "跳过缺失模型" }).click();

  await expect.poll(() => state.imageClusterCreateCalls).toBe(1);
  await expect.poll(() => state.imageClusterGetCalls).toBe(1);
  expect(state.lastImageClusterPayload).toMatchObject({
    root_id: "root_1",
    tightness: "standard",
    similarity_preset: "balanced_visual",
    missing_vector_policy: "skip",
    large_scope_policy: "degraded",
  });

  const workbench = page.getByRole("main", { name: "三维聚类工作台" });
  const overview = page.getByLabel("聚类整理概览");
  await expect(workbench).toBeVisible();
  const spatialScene = page.getByRole("region", { name: "三维聚类空间" });
  await expect(spatialScene).toBeVisible();
  await expect(spatialScene).toContainText("X / Y / Z 三轴相似度布局");
  await expect(spatialScene.getByRole("group", { name: "三维场景交互区" })).toBeVisible();
  await expect(page.getByLabel("聚类整理队列")).toContainText("海边连拍");
  await expect(overview).toContainText("1 个相似簇");
  await expect(overview).toContainText("3 张图片");
  await expect(overview).toContainText("1 缺向量");

  const queue = page.getByLabel("聚类整理队列");
  await expect(queue.locator(".cluster-pick-row .cluster-pick-thumb")).toHaveCount(1);
  for (const viewport of [
    { width: 1280, height: 720 },
    { width: 1600, height: 900 },
  ]) {
    await page.setViewportSize(viewport);
    const overviewBox = await overview.boundingBox();
    const queueBox = await queue.boundingBox();
    if (!overviewBox || !queueBox) throw new Error("概览卡或整理队列没有显示");
    expect(overviewBox.y + overviewBox.height).toBeLessThanOrEqual(queueBox.y);
  }
  await page.setViewportSize({ width: 1280, height: 720 });

  const rightRail = page.locator(".cluster-right-summary");
  await expect(rightRail).toContainText("聚类图谱");
  await expect(rightRail).toContainText("分析完成");
  await expect(rightRail).toContainText("参与聚类");
  await expect(rightRail).toContainText("未成簇");

  const sceneInteraction = spatialScene.getByRole("group", { name: "三维场景交互区" });
  await sceneInteraction.focus();
  await page.keyboard.press("ArrowRight");
  await expect(spatialScene.getByRole("button", { name: "重置三维空间到默认等距视角" })).toBeEnabled();
  await spatialScene.getByRole("button", { name: "重置三维空间到默认等距视角" }).click();
  await expect(spatialScene.getByRole("button", { name: "三维空间已是默认等距视角" })).toBeDisabled();

  const sceneBox = await sceneInteraction.boundingBox();
  if (!sceneBox) throw new Error("三维场景没有可交互区域");
  await page.keyboard.down("Shift");
  await page.mouse.move(sceneBox.x + sceneBox.width * 0.56, sceneBox.y + sceneBox.height * 0.52);
  await page.mouse.down();
  await page.mouse.move(sceneBox.x + sceneBox.width * 0.62, sceneBox.y + sceneBox.height * 0.58, { steps: 3 });
  await expect(sceneInteraction).toHaveClass(/dragging-pan/);
  await page.mouse.up();
  await page.keyboard.up("Shift");
  await sceneInteraction.hover({ position: { x: sceneBox.width * 0.7, y: sceneBox.height * 0.7 } });
  await page.mouse.wheel(0, -240);
  await expect(spatialScene).toContainText("115%");

  const representativeNode = spatialScene.locator(".cluster-scene-node.representative");
  await expect(representativeNode).toHaveCount(1);
  await representativeNode.click();
  const clusterDetail = page.getByRole("complementary", { name: "当前簇整理", exact: true });
  await expect(clusterDetail).toContainText("海边连拍");
  await expect(clusterDetail).toContainText("平均相似 94%");
  await expect(rightRail).toContainText("当前簇 · 海边连拍");
  await expect(rightRail).toContainText("代表图");

  await page.getByRole("region", { name: "簇状态筛选" }).getByRole("button", { name: "已收藏 0" }).click();
  await expect(clusterDetail).toContainText("选择一个相似簇");
  await page.getByRole("region", { name: "簇状态筛选" }).getByRole("button", { name: "全部 1" }).click();

  const memberNode = spatialScene.locator(".cluster-scene-node.member");
  await expect(memberNode).toHaveCount(1);
  await memberNode.click();
  const loupe = page.locator(".loupe-backdrop");
  await expect(loupe).toBeVisible();
  await expect(loupe.locator(".loupe-title")).toHaveText("image-b.jpg");
  await loupe.locator('button[title="关闭"]').click();

  await expect(workbench).toBeVisible();
  await overview.getByRole("button", { name: "返回浏览" }).click();
  await expect(workbench).toBeHidden();
  await expect(page.locator(".asset-tile")).toHaveCount(4);
});
