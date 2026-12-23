import { describe, expect, it } from "vitest";
import {
  DEFAULT_CLUSTER_SCENE_CAMERA,
  cameraForPreset,
  cameraMatches,
  orbitClusterSceneCamera,
  panClusterSceneCamera,
  projectClusterScenePoint,
  zoomClusterSceneCamera,
} from "../components/cluster-graph/clusterScene3dMath";

describe("clusterScene3dMath", () => {
  it("projects depth into distinct screen positions and depth scales", () => {
    const camera = cameraForPreset("isometric");
    const near = projectClusterScenePoint({ x: 0.5, y: 0.5, z: 1 }, camera);
    const far = projectClusterScenePoint({ x: 0.5, y: 0.5, z: 0 }, camera);

    expect(near.x).not.toBeCloseTo(far.x, 4);
    expect(near.y).not.toBeCloseTo(far.y, 4);
    expect(near.depth).not.toBeCloseTo(far.depth, 4);
    expect(near.scale).not.toBeCloseTo(far.scale, 4);
  });

  it("keeps camera operations immutable and clamps interaction limits", () => {
    const initial = cameraForPreset("isometric");
    const orbited = orbitClusterSceneCamera(initial, 420, -200);
    const panned = panClusterSceneCamera(orbited, 5, -5);
    const zoomedIn = zoomClusterSceneCamera(panned, 20);
    const zoomedOut = zoomClusterSceneCamera(zoomedIn, -20);

    expect(initial).toEqual(DEFAULT_CLUSTER_SCENE_CAMERA);
    expect(initial).not.toBe(orbited);
    expect(orbited.pitch).toBe(-78);
    expect(panned.panX).toBe(0.7);
    expect(panned.panY).toBe(-0.7);
    expect(zoomedIn.zoom).toBe(2.5);
    expect(zoomedOut.zoom).toBe(0.65);
  });

  it("provides stable, resettable camera presets", () => {
    expect(cameraForPreset("front")).toMatchObject({ yaw: 0, pitch: 0 });
    expect(cameraForPreset("top")).toMatchObject({ yaw: 0, pitch: -72 });
    expect(cameraMatches(cameraForPreset("isometric"), DEFAULT_CLUSTER_SCENE_CAMERA)).toBe(true);
    expect(cameraForPreset("isometric")).not.toBe(DEFAULT_CLUSTER_SCENE_CAMERA);
  });
});
