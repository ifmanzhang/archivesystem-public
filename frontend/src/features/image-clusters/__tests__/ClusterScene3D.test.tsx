import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Asset } from "../../../types";
import type { ImageClusterMapNode, ImageClusterResult } from "../models";
import { ClusterScene3D } from "../components/cluster-graph/ClusterScene3D";
import { cameraForPreset, projectClusterScenePoint } from "../components/cluster-graph/clusterScene3dMath";
import { CLUSTER_SCENE_CANVAS_NODE_THRESHOLD } from "../components/cluster-graph/clusterScene3dRendering";

const CANVAS_BOUNDS = {
  x: 0,
  y: 0,
  left: 0,
  top: 0,
  right: 1000,
  bottom: 600,
  width: 1000,
  height: 600,
  toJSON: () => ({}),
} as DOMRect;

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("ClusterScene3D rendering strategy", () => {
  it("keeps every point as an accessible DOM button for a small scene", () => {
    const result = makeResult(4);
    const { container } = renderScene(result);

    expect(container.querySelector("[data-testid='cluster-scene-point-canvas']")).toBeNull();
    const nodeLayer = container.querySelector(".cluster-scene-node-layer");
    expect(nodeLayer?.getAttribute("data-render-strategy")).toBe("accessible-dom");
    expect(nodeLayer?.querySelectorAll(".cluster-scene-node")).toHaveLength(4);
    expect(screen.getByRole("button", { name: /成员 member-0\.jpg/ })).toBeTruthy();
  });

  it("moves a thousand dense member points to canvas while representatives stay tabbable", () => {
    installCanvasMocks();
    const result = makeResult(1001);
    const { container } = renderScene(result);

    fireEvent.click(screen.getByRole("button", { name: "放大三维空间到 115%" }));
    fireEvent.click(screen.getByRole("button", { name: "放大三维空间到 130%" }));

    const canvas = screen.getByTestId("cluster-scene-point-canvas");
    expect(canvas.getAttribute("data-node-count")).toBe("1000");
    const nodeLayer = container.querySelector(".cluster-scene-node-layer");
    expect(nodeLayer?.getAttribute("data-render-strategy")).toBe("hybrid-canvas");
    expect(nodeLayer?.querySelectorAll(".cluster-scene-node")).toHaveLength(1);
    expect(screen.getByRole("button", { name: /代表图 representative\.jpg/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /成员 member-0\.jpg/ })).toBeNull();
  });

  it("picks a canvas point for hover and promotes it to an interactive DOM node", () => {
    installCanvasMocks();
    const frames: FrameRequestCallback[] = [];
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) => {
      frames.push(callback);
      return frames.length;
    });
    vi.spyOn(window, "cancelAnimationFrame").mockImplementation(() => undefined);
    const result = makeResult(CLUSTER_SCENE_CANVAS_NODE_THRESHOLD + 4);
    renderScene(result);
    const member = result.map_nodes[1];
    const point = pointClientPosition(member);
    const interaction = screen.getByRole("group", { name: "三维场景交互区" });

    fireEvent.pointerMove(interaction, { pointerId: 4, clientX: point.x, clientY: point.y });
    expect(frames).toHaveLength(1);
    expect(screen.queryByRole("button", { name: /成员 member-0\.jpg/ })).toBeNull();

    act(() => frames.shift()?.(16));

    expect(screen.getByRole("button", { name: /成员 member-0\.jpg/ })).toBeTruthy();
    expect(screen.getByText("member-0.jpg")).toBeTruthy();
  });

  it("opens a canvas member on a click without requiring a DOM point first", () => {
    installCanvasMocks();
    const result = makeResult(CLUSTER_SCENE_CANVAS_NODE_THRESHOLD + 4);
    const onSelectCluster = vi.fn();
    const onOpenAsset = vi.fn();
    renderScene(result, { onSelectCluster, onOpenAsset });
    const member = result.map_nodes[1];
    const point = pointClientPosition(member);
    const interaction = screen.getByRole("group", { name: "三维场景交互区" });

    fireEvent.pointerDown(interaction, { pointerId: 8, button: 0, clientX: point.x, clientY: point.y });
    fireEvent.pointerUp(interaction, { pointerId: 8, button: 0, clientX: point.x, clientY: point.y });

    expect(onSelectCluster).toHaveBeenCalledWith("cluster-1");
    expect(onOpenAsset).toHaveBeenCalledWith(expect.objectContaining({ asset_id: "member-0" }));
  });

  it("commits a quick drag released before the pending animation frame without opening the point", () => {
    installCanvasMocks();
    const frames: FrameRequestCallback[] = [];
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) => {
      frames.push(callback);
      return frames.length;
    });
    vi.spyOn(window, "cancelAnimationFrame").mockImplementation(() => undefined);
    const result = makeResult(CLUSTER_SCENE_CANVAS_NODE_THRESHOLD + 4);
    const onOpenAsset = vi.fn();
    renderScene(result, { onOpenAsset });
    const interaction = screen.getByRole("group", { name: "三维场景交互区" });
    const representative = screen.getByRole("button", { name: /代表图 representative\.jpg/ }) as HTMLButtonElement;
    const initialPosition = `${representative.style.left}:${representative.style.top}`;
    const point = pointClientPosition(result.map_nodes[1]);

    fireEvent.pointerDown(interaction, { pointerId: 9, button: 0, clientX: point.x, clientY: point.y });
    fireEvent.pointerMove(interaction, { pointerId: 9, clientX: point.x + 80, clientY: point.y + 45 });
    expect(frames).toHaveLength(1);
    fireEvent.pointerUp(interaction, { pointerId: 9, button: 0, clientX: point.x + 80, clientY: point.y + 45 });

    expect(`${representative.style.left}:${representative.style.top}`).not.toBe(initialPosition);
    expect(onOpenAsset).not.toHaveBeenCalled();
  });

  it("treats a sub-threshold canvas gesture as a click whether its frame runs before release or not", () => {
    installCanvasMocks();
    const frames: FrameRequestCallback[] = [];
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) => {
      frames.push(callback);
      return frames.length;
    });
    vi.spyOn(window, "cancelAnimationFrame").mockImplementation(() => undefined);
    const result = makeResult(CLUSTER_SCENE_CANVAS_NODE_THRESHOLD + 4);
    const point = pointClientPosition(result.map_nodes[1]);
    const beforeFrameOpen = vi.fn();
    renderScene(result, { onOpenAsset: beforeFrameOpen });
    let interaction = screen.getByRole("group", { name: "三维场景交互区" });

    fireEvent.pointerDown(interaction, { pointerId: 10, button: 0, clientX: point.x, clientY: point.y });
    fireEvent.pointerMove(interaction, { pointerId: 10, clientX: point.x + 5, clientY: point.y });
    fireEvent.pointerUp(interaction, { pointerId: 10, button: 0, clientX: point.x + 5, clientY: point.y });
    expect(beforeFrameOpen).toHaveBeenCalledWith(expect.objectContaining({ asset_id: "member-0" }));

    cleanup();
    frames.length = 0;
    const afterFrameOpen = vi.fn();
    renderScene(result, { onOpenAsset: afterFrameOpen });
    interaction = screen.getByRole("group", { name: "三维场景交互区" });
    fireEvent.pointerDown(interaction, { pointerId: 11, button: 0, clientX: point.x, clientY: point.y });
    fireEvent.pointerMove(interaction, { pointerId: 11, clientX: point.x + 5, clientY: point.y });
    act(() => frames.shift()?.(16));
    fireEvent.pointerUp(interaction, { pointerId: 11, button: 0, clientX: point.x + 5, clientY: point.y });

    expect(afterFrameOpen).toHaveBeenCalledWith(expect.objectContaining({ asset_id: "member-0" }));
  });

  it("coalesces a burst of drag pointermoves into one animation-frame camera update", () => {
    installCanvasMocks();
    const frames: FrameRequestCallback[] = [];
    const requestFrame = vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) => {
      frames.push(callback);
      return frames.length;
    });
    vi.spyOn(window, "cancelAnimationFrame").mockImplementation(() => undefined);
    const result = makeResult(CLUSTER_SCENE_CANVAS_NODE_THRESHOLD + 4);
    renderScene(result);
    const interaction = screen.getByRole("group", { name: "三维场景交互区" });
    const representative = screen.getByRole("button", { name: /代表图 representative\.jpg/ }) as HTMLButtonElement;
    const initialPosition = `${representative.style.left}:${representative.style.top}`;

    fireEvent.pointerDown(interaction, { pointerId: 12, button: 0, clientX: 10, clientY: 10 });
    fireEvent.pointerMove(interaction, { pointerId: 12, clientX: 70, clientY: 40 });
    fireEvent.pointerMove(interaction, { pointerId: 12, clientX: 120, clientY: 75 });
    fireEvent.pointerMove(interaction, { pointerId: 12, clientX: 160, clientY: 95 });

    expect(requestFrame).toHaveBeenCalledTimes(1);
    expect(`${representative.style.left}:${representative.style.top}`).toBe(initialPosition);

    act(() => frames.shift()?.(16));

    expect(`${representative.style.left}:${representative.style.top}`).not.toBe(initialPosition);
  });
});

function renderScene(
  result: ImageClusterResult,
  overrides: Partial<Parameters<typeof ClusterScene3D>[0]> = {},
) {
  return render(
    <ClusterScene3D
      result={result}
      selectedClusterId={null}
      onSelectCluster={vi.fn()}
      onOpenAsset={vi.fn()}
      {...overrides}
    />,
  );
}

function makeResult(nodeCount: number): ImageClusterResult {
  const representative = makeAsset("representative", "representative.jpg");
  const firstMember = makeAsset("member-0", "member-0.jpg");
  const mapNodes: ImageClusterMapNode[] = [
    {
      asset_id: representative.asset_id,
      cluster_id: "cluster-1",
      role: "representative",
      asset: representative,
      x: 0.2,
      y: 0.3,
      z: 0.72,
      similarity_to_representative: 1,
    },
  ];
  for (let index = 0; index < nodeCount - 1; index += 1) {
    mapNodes.push({
      asset_id: `member-${index}`,
      cluster_id: "cluster-1",
      role: "member",
      asset: index === 0 ? firstMember : null,
      x: index === 0 ? 0.66 : 0.08 + ((index % 17) / 17) * 0.32,
      y: index === 0 ? 0.66 : 0.08 + ((Math.floor(index / 17) % 17) / 17) * 0.32,
      z: index === 0 ? 0.66 : 0.08 + ((index % 13) / 13) * 0.32,
      similarity_to_representative: 0.9,
    });
  }
  return {
    job: {
      job_id: "job-3d-test",
      root_id: "root-1",
      status: "completed",
      scan_phase: "completed",
      run_id: "run-1",
      tightness: "standard",
      similarity_profile: null,
      algorithm_mode: null,
      result_ready: true,
      result_path: null,
      total_images: nodeCount,
      vector_images: nodeCount,
      missing_vectors: 0,
      clustered_images: nodeCount,
      singleton_images: 0,
      cluster_count: 1,
      error_message: null,
      progress: null,
    },
    run_id: "run-1",
    generated_at: null,
    scope_label: "测试三维场景",
    scope_hash: null,
    model_id: null,
    qdrant_collection: null,
    tightness: "standard",
    similarity_profile: null,
    feature_availability: [],
    weighted_similarity_summary: null,
    missing_vector_policy: null,
    large_scope_policy: null,
    algorithm_mode: null,
    stale: false,
    total_images: nodeCount,
    vector_images: nodeCount,
    missing_vectors: 0,
    clustered_images: nodeCount,
    singleton_images: 0,
    cluster_count: 1,
    warnings: [],
    map_layout: { method: "umap", random_seed: 42, coordinate_space: "unit_cube", point_count: nodeCount },
    map_nodes: mapNodes,
    map_edges: [],
    clusters: [
      {
        cluster_id: "cluster-1",
        group_id: null,
        canonical_group_id: null,
        label: "测试簇",
        status: "active",
        reviewed: false,
        collection_id: null,
        size: nodeCount,
        average_similarity: 0.9,
        max_similarity: 1,
        representative_asset_id: representative.asset_id,
        preview_nodes: [
          { asset: representative, role: "representative", similarity_to_representative: 1 },
          { asset: firstMember, role: "member", similarity_to_representative: 0.9 },
        ],
        preview_edges: [],
        edge_count: 0,
      },
    ],
    singletons: { count: 0, preview_nodes: [] },
  };
}

function makeAsset(assetId: string, relativePath: string): Asset {
  return {
    asset_id: assetId,
    root_id: "root-1",
    root_name: "测试目录",
    relative_path: relativePath,
    size_bytes: 100,
    mtime_ns: 1,
    file_format: "jpg",
    media_type: "image",
    scan_status: "ready",
    updated_at: "2026-07-11T00:00:00Z",
  };
}

function pointClientPosition(node: ImageClusterMapNode) {
  const projection = projectClusterScenePoint(node, cameraForPreset("isometric"));
  return { x: projection.x * CANVAS_BOUNDS.width, y: projection.y * CANVAS_BOUNDS.height };
}

function installCanvasMocks() {
  vi.stubGlobal("PointerEvent", MouseEvent);
  vi.spyOn(HTMLCanvasElement.prototype, "getBoundingClientRect").mockReturnValue(CANVAS_BOUNDS);
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    setTransform: vi.fn(),
    clearRect: vi.fn(),
    save: vi.fn(),
    restore: vi.fn(),
    beginPath: vi.fn(),
    arc: vi.fn(),
    fill: vi.fn(),
    stroke: vi.fn(),
    globalAlpha: 1,
    fillStyle: "",
    strokeStyle: "",
    lineWidth: 1,
  } as unknown as CanvasRenderingContext2D);
}
