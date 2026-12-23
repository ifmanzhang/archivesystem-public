import { MAP_MAX_ZOOM, MAP_MIN_ZOOM, clampNumber, clampUnit } from "./clusterGraphFormatting";

export type ScenePoint3D = {
  x: number;
  y: number;
  z: number;
};

export type ClusterSceneCamera = {
  yaw: number;
  pitch: number;
  zoom: number;
  panX: number;
  panY: number;
};

export type ClusterSceneCameraPreset = "isometric" | "front" | "top";

export type ProjectedScenePoint = {
  x: number;
  y: number;
  depth: number;
  scale: number;
};

const CAMERA_DISTANCE = 2.6;
const SCENE_FILL = 0.86;
const MIN_PITCH = -78;
const MAX_PITCH = 72;
const MAX_PAN = 0.7;

const PRESET_CAMERAS: Record<ClusterSceneCameraPreset, ClusterSceneCamera> = {
  isometric: { yaw: -36, pitch: -22, zoom: 1, panX: 0, panY: 0 },
  front: { yaw: 0, pitch: 0, zoom: 1, panX: 0, panY: 0 },
  top: { yaw: 0, pitch: -72, zoom: 1, panX: 0, panY: 0 },
};

export const DEFAULT_CLUSTER_SCENE_CAMERA = cameraForPreset("isometric");

export function cameraForPreset(preset: ClusterSceneCameraPreset): ClusterSceneCamera {
  return { ...PRESET_CAMERAS[preset] };
}

export function orbitClusterSceneCamera(
  camera: ClusterSceneCamera,
  deltaYaw: number,
  deltaPitch: number,
): ClusterSceneCamera {
  return {
    ...camera,
    yaw: normalizeDegrees(camera.yaw + deltaYaw),
    pitch: clampNumber(camera.pitch + deltaPitch, MIN_PITCH, MAX_PITCH),
  };
}

export function panClusterSceneCamera(
  camera: ClusterSceneCamera,
  deltaX: number,
  deltaY: number,
): ClusterSceneCamera {
  return {
    ...camera,
    panX: clampNumber(camera.panX + deltaX, -MAX_PAN, MAX_PAN),
    panY: clampNumber(camera.panY + deltaY, -MAX_PAN, MAX_PAN),
  };
}

export function zoomClusterSceneCamera(camera: ClusterSceneCamera, delta: number): ClusterSceneCamera {
  return {
    ...camera,
    zoom: clampNumber(Number((camera.zoom + delta).toFixed(2)), MAP_MIN_ZOOM, MAP_MAX_ZOOM),
  };
}

export function projectClusterScenePoint(point: ScenePoint3D, camera: ClusterSceneCamera): ProjectedScenePoint {
  const sourceX = clampUnit(point.x) - 0.5;
  const sourceY = 0.5 - clampUnit(point.y);
  const sourceZ = clampUnit(point.z) - 0.5;
  const yaw = degreesToRadians(camera.yaw);
  const pitch = degreesToRadians(camera.pitch);
  const yawX = sourceX * Math.cos(yaw) - sourceZ * Math.sin(yaw);
  const yawZ = sourceX * Math.sin(yaw) + sourceZ * Math.cos(yaw);
  const pitchY = sourceY * Math.cos(pitch) - yawZ * Math.sin(pitch);
  const pitchZ = sourceY * Math.sin(pitch) + yawZ * Math.cos(pitch);
  const perspective = CAMERA_DISTANCE / (CAMERA_DISTANCE - pitchZ);
  const sceneScale = SCENE_FILL * camera.zoom * perspective;

  return {
    x: 0.5 + yawX * sceneScale + camera.panX,
    y: 0.5 - pitchY * sceneScale + camera.panY,
    depth: clampNumber((pitchZ + 0.85) / 1.7, 0, 1),
    scale: clampNumber(perspective, 0.72, 1.4),
  };
}

export function cameraMatches(left: ClusterSceneCamera, right: ClusterSceneCamera, epsilon = 0.001) {
  return (
    Math.abs(left.yaw - right.yaw) <= epsilon &&
    Math.abs(left.pitch - right.pitch) <= epsilon &&
    Math.abs(left.zoom - right.zoom) <= epsilon &&
    Math.abs(left.panX - right.panX) <= epsilon &&
    Math.abs(left.panY - right.panY) <= epsilon
  );
}

function normalizeDegrees(value: number) {
  const normalized = ((value + 180) % 360 + 360) % 360 - 180;
  return normalized === -180 ? 180 : normalized;
}

function degreesToRadians(value: number) {
  return (value * Math.PI) / 180;
}
