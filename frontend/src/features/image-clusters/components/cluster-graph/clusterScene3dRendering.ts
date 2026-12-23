import type { ImageClusterMapNode } from "../../models";
import type { ProjectedScenePoint } from "./clusterScene3dMath";

export type ClusterSceneProjectedNode = ImageClusterMapNode & {
  projection: ProjectedScenePoint;
};

export type ClusterSceneViewport = {
  left: number;
  top: number;
  width: number;
  height: number;
};

export type ClusterSceneNodeState = {
  status: string | null;
  reviewed: boolean;
};

export type ClusterSceneCanvasDrawState = {
  nodes: readonly ClusterSceneProjectedNode[];
  selectedClusterId: string | null;
  clusterStateById: ReadonlyMap<string, ClusterSceneNodeState>;
};

export const CLUSTER_SCENE_CANVAS_NODE_THRESHOLD = 240;
export const CLUSTER_SCENE_PICK_RADIUS = 15;

export function shouldUseClusterSceneCanvas(nodes: readonly ClusterSceneProjectedNode[]) {
  return nodes.length > CLUSTER_SCENE_CANVAS_NODE_THRESHOLD;
}

export function clusterSceneDomNodes(
  nodes: readonly ClusterSceneProjectedNode[],
  useCanvas: boolean,
  promotedAssetIds: ReadonlySet<string>,
) {
  if (!useCanvas) return nodes;
  return nodes.filter((node) => node.role === "representative" || promotedAssetIds.has(node.asset_id));
}

export function clusterSceneCanvasNodes(
  nodes: readonly ClusterSceneProjectedNode[],
  useCanvas: boolean,
  promotedAssetIds: ReadonlySet<string>,
) {
  if (!useCanvas) return [];
  return nodes.filter((node) => node.role !== "representative" && !promotedAssetIds.has(node.asset_id));
}

export function pickClusterSceneCanvasNode(
  nodes: readonly ClusterSceneProjectedNode[],
  viewport: ClusterSceneViewport,
  clientX: number,
  clientY: number,
) {
  if (viewport.width <= 0 || viewport.height <= 0) return null;
  let closest: ClusterSceneProjectedNode | null = null;
  let closestDistanceSquared = Number.POSITIVE_INFINITY;

  // Nodes are projected from far to near. Iterating backwards gives the visually
  // top-most point priority when multiple dense points share the same hit area.
  for (let index = nodes.length - 1; index >= 0; index -= 1) {
    const node = nodes[index];
    const x = viewport.left + node.projection.x * viewport.width;
    const y = viewport.top + node.projection.y * viewport.height;
    const deltaX = clientX - x;
    const deltaY = clientY - y;
    const distanceSquared = deltaX * deltaX + deltaY * deltaY;
    const radius = Math.max(CLUSTER_SCENE_PICK_RADIUS, 7 * node.projection.scale);
    if (distanceSquared > radius * radius || distanceSquared >= closestDistanceSquared) continue;
    closest = node;
    closestDistanceSquared = distanceSquared;
  }
  return closest;
}

export function drawClusterSceneCanvas(canvas: HTMLCanvasElement | null, state: ClusterSceneCanvasDrawState) {
  if (!canvas) return;
  const bounds = canvas.getBoundingClientRect();
  const width = Math.round(bounds.width || canvas.clientWidth);
  const height = Math.round(bounds.height || canvas.clientHeight);
  if (width <= 0 || height <= 0) return;
  const pixelRatio = clampNumber(window.devicePixelRatio || 1, 1, 2);
  const renderWidth = Math.max(1, Math.round(width * pixelRatio));
  const renderHeight = Math.max(1, Math.round(height * pixelRatio));
  if (canvas.width !== renderWidth) canvas.width = renderWidth;
  if (canvas.height !== renderHeight) canvas.height = renderHeight;
  const context = canvas.getContext("2d");
  if (!context) return;
  context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
  context.clearRect(0, 0, width, height);

  for (const node of state.nodes) {
    const x = node.projection.x * width;
    const y = node.projection.y * height;
    const radius = (node.role === "singleton" ? 4.5 : 5.5) * node.projection.scale;
    if (x < -radius || x > width + radius || y < -radius || y > height + radius) continue;
    const clusterState = node.cluster_id ? state.clusterStateById.get(node.cluster_id) : undefined;
    const selected = Boolean(node.cluster_id && node.cluster_id === state.selectedClusterId);
    const dimmed = Boolean(state.selectedClusterId && node.cluster_id !== state.selectedClusterId);
    const baseOpacity = clampNumber(0.56 + node.projection.depth * 0.44, 0.56, 1);
    const opacity = clusterState?.status === "ignored" ? 0.2 : dimmed ? 0.16 : baseOpacity;
    const fill = node.role === "singleton" ? "#9aa3a1" : "#8fe4d8";
    const stroke =
      clusterState?.status === "fixed"
        ? "#8bb8ff"
        : clusterState?.status === "saved"
          ? "#a8c97c"
          : node.role === "singleton"
            ? "#747f7e"
            : "#71aaa2";

    context.save();
    context.globalAlpha = opacity;
    if (selected) {
      context.beginPath();
      context.arc(x, y, radius + 4, 0, Math.PI * 2);
      context.strokeStyle = "rgba(244, 214, 125, 0.5)";
      context.lineWidth = 3;
      context.stroke();
    }
    if (clusterState?.reviewed && clusterState.status !== "ignored") {
      context.beginPath();
      context.arc(x, y, radius + 2, 0, Math.PI * 2);
      context.strokeStyle = "rgba(255, 255, 255, 0.46)";
      context.lineWidth = 1.5;
      context.stroke();
    }
    context.beginPath();
    context.arc(x, y, radius, 0, Math.PI * 2);
    context.fillStyle = fill;
    context.fill();
    context.strokeStyle = selected ? "#ffe49a" : stroke;
    context.lineWidth = selected ? 1.8 : 1;
    context.stroke();
    context.restore();
  }
}

function clampNumber(value: number, minimum: number, maximum: number) {
  return Math.min(maximum, Math.max(minimum, value));
}
