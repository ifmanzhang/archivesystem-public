import { Axis3D, Box, Compass, Minus, Plus, RotateCcw } from "lucide-react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent, type WheelEvent } from "react";
import { ThumbnailPreview } from "../../../../components/ThumbnailPreview";
import type { Asset } from "../../../../types";
import { assetTitle } from "../../../../utils/gallery";
import type { ImageClusterMapNode, ImageClusterResult } from "../../models";
import {
  MAP_EDGE_LIMIT,
  MAP_MAX_ZOOM,
  MAP_MIN_ZOOM,
  clampNumber,
  formatCount,
  formatPercent,
  imageClusterMapMethodLabel,
  mapRenderLimit,
} from "./clusterGraphFormatting";
import {
  DEFAULT_CLUSTER_SCENE_CAMERA,
  cameraForPreset,
  cameraMatches,
  orbitClusterSceneCamera,
  panClusterSceneCamera,
  projectClusterScenePoint,
  zoomClusterSceneCamera,
  type ClusterSceneCamera,
  type ClusterSceneCameraPreset,
  type ScenePoint3D,
} from "./clusterScene3dMath";
import {
  clusterSceneCanvasNodes,
  clusterSceneDomNodes,
  drawClusterSceneCanvas,
  pickClusterSceneCanvasNode,
  shouldUseClusterSceneCanvas,
  type ClusterSceneCanvasDrawState,
  type ClusterSceneNodeState,
  type ClusterSceneProjectedNode,
} from "./clusterScene3dRendering";

type SceneDrag = {
  pointerId: number;
  mode: "orbit" | "pan";
  x: number;
  y: number;
  camera: ClusterSceneCamera;
  candidateNode: ClusterSceneProjectedNode | null;
  moved: boolean;
};

type PendingScenePointerMove = {
  kind: "drag" | "hover";
  pointerId: number;
  x: number;
  y: number;
  width: number;
  height: number;
};

type SceneGuideSegment = {
  id: string;
  start: ScenePoint3D;
  end: ScenePoint3D;
  kind: "cube" | "grid" | "axis-x" | "axis-y" | "axis-z";
};

const CAMERA_PRESETS: Array<{ value: ClusterSceneCameraPreset; label: string; title: string }> = [
  { value: "isometric", label: "等距", title: "切换到等距三维视角" },
  { value: "front", label: "正面", title: "切换到正面视角" },
  { value: "top", label: "俯视", title: "切换到俯视视角" },
];

const SCENE_GUIDES = buildSceneGuides();
const SCENE_DRAG_THRESHOLD = 6;

export function ClusterScene3D({
  result,
  selectedClusterId,
  onSelectCluster,
  onOpenAsset,
}: {
  result: ImageClusterResult;
  selectedClusterId: string | null;
  onSelectCluster: (clusterId: string | null) => void;
  onOpenAsset: (asset: Asset) => void;
}) {
  const [camera, setCamera] = useState<ClusterSceneCamera>(() => cameraForPreset("isometric"));
  const [dragMode, setDragMode] = useState<SceneDrag["mode"] | null>(null);
  const [hoveredAssetId, setHoveredAssetId] = useState<string | null>(null);
  const [activeAssetId, setActiveAssetId] = useState<string | null>(null);
  const dragRef = useRef<SceneDrag | null>(null);
  const shiftPressedRef = useRef(false);
  const lastWheelAtRef = useRef(0);
  const pointCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const pointerMoveFrameRef = useRef<number | null>(null);
  const pendingPointerMoveRef = useRef<PendingScenePointerMove | null>(null);
  const activeJobId = result.job.job_id;
  const clusterLabelById = useMemo(() => {
    const labels = new Map<string, string>();
    result.clusters.forEach((cluster, index) => labels.set(cluster.cluster_id, cluster.label || `簇 ${index + 1}`));
    return labels;
  }, [result.clusters]);
  const clusterStateById = useMemo(() => {
    const states = new Map<string, ClusterSceneNodeState>();
    result.clusters.forEach((cluster) => states.set(cluster.cluster_id, { status: cluster.status || null, reviewed: Boolean(cluster.reviewed) }));
    return states;
  }, [result.clusters]);
  const selectedCluster = selectedClusterId ? result.clusters.find((cluster) => cluster.cluster_id === selectedClusterId) || null : null;
  const assetById = useMemo(() => {
    const assets = new Map<string, Asset>();
    for (const node of result.map_nodes || []) {
      if (node.asset) assets.set(node.asset_id, node.asset);
    }
    for (const cluster of result.clusters) {
      for (const node of cluster.preview_nodes) assets.set(node.asset.asset_id, node.asset);
    }
    for (const node of result.singletons.preview_nodes) assets.set(node.asset.asset_id, node.asset);
    return assets;
  }, [result]);
  const mapNodes = useMemo(
    () =>
      (result.map_nodes || []).map((node) => ({
        ...node,
        asset: node.asset || assetById.get(node.asset_id) || null,
        z: Number.isFinite(node.z) ? node.z : 0.5,
      })),
    [assetById, result.map_nodes],
  );
  const mapNodeLimit = mapRenderLimit(camera.zoom);
  const visibleMapNodes = useMemo(() => {
    const representatives = mapNodes.filter((node) => node.role === "representative");
    const otherNodes = mapNodes.filter((node) => node.role !== "representative");
    const remainingSlots = Math.max(0, mapNodeLimit - representatives.length);
    return [...representatives, ...otherNodes.slice(0, remainingSlots)];
  }, [mapNodeLimit, mapNodes]);
  const projectedNodes = useMemo<ClusterSceneProjectedNode[]>(
    () =>
      visibleMapNodes
        .map((node) => ({ ...node, projection: projectClusterScenePoint(node, camera) }))
        .sort((left, right) => left.projection.depth - right.projection.depth),
    [camera, visibleMapNodes],
  );
  const projectedNodeById = useMemo(() => new Map(projectedNodes.map((node) => [node.asset_id, node])), [projectedNodes]);
  const visibleNodeIds = useMemo(() => new Set(visibleMapNodes.map((node) => node.asset_id)), [visibleMapNodes]);
  const visibleEdges = useMemo(
    () =>
      (result.map_edges || [])
        .filter((edge) => visibleNodeIds.has(edge.source_asset_id) && visibleNodeIds.has(edge.target_asset_id))
        .slice(0, MAP_EDGE_LIMIT),
    [result.map_edges, visibleNodeIds],
  );
  const usePointCanvas = shouldUseClusterSceneCanvas(projectedNodes);
  const promotedAssetIds = useMemo(() => {
    const ids = new Set<string>();
    if (activeAssetId) ids.add(activeAssetId);
    if (hoveredAssetId) ids.add(hoveredAssetId);
    return ids;
  }, [activeAssetId, hoveredAssetId]);
  const domNodes = useMemo(
    () => clusterSceneDomNodes(projectedNodes, usePointCanvas, promotedAssetIds),
    [projectedNodes, promotedAssetIds, usePointCanvas],
  );
  const canvasNodes = useMemo(
    () => clusterSceneCanvasNodes(projectedNodes, usePointCanvas, promotedAssetIds),
    [projectedNodes, promotedAssetIds, usePointCanvas],
  );
  const canvasNodesRef = useRef<readonly ClusterSceneProjectedNode[]>(canvasNodes);
  canvasNodesRef.current = canvasNodes;
  const canvasDrawStateRef = useRef<ClusterSceneCanvasDrawState>({ nodes: canvasNodes, selectedClusterId, clusterStateById });
  canvasDrawStateRef.current = { nodes: canvasNodes, selectedClusterId, clusterStateById };
  const projectedGuides = useMemo(
    () =>
      SCENE_GUIDES.map((guide) => ({
        ...guide,
        startProjection: projectClusterScenePoint(guide.start, camera),
        endProjection: projectClusterScenePoint(guide.end, camera),
      })),
    [camera],
  );
  const axisLabels = useMemo(
    () => [
      { label: "X", className: "axis-x", projection: projectClusterScenePoint({ x: 1, y: 1, z: 0 }, camera) },
      { label: "Y", className: "axis-y", projection: projectClusterScenePoint({ x: 0, y: 0, z: 0 }, camera) },
      { label: "Z", className: "axis-z", projection: projectClusterScenePoint({ x: 0, y: 1, z: 1 }, camera) },
    ],
    [camera],
  );
  const hoveredNode = hoveredAssetId ? projectedNodeById.get(hoveredAssetId) || null : null;
  const hiddenMapNodeCount = Math.max(0, mapNodes.length - visibleMapNodes.length);
  const isPlanarCompatibility = result.map_layout?.coordinate_space !== "unit_cube";
  const canZoomOut = camera.zoom > MAP_MIN_ZOOM;
  const canZoomIn = camera.zoom < MAP_MAX_ZOOM;
  const viewIsDefault = cameraMatches(camera, DEFAULT_CLUSTER_SCENE_CAMERA);
  const zoomOutTargetPercent = Math.round(zoomClusterSceneCamera(camera, -0.15).zoom * 100);
  const zoomInTargetPercent = Math.round(zoomClusterSceneCamera(camera, 0.15).zoom * 100);
  const zoomOutDescription = canZoomOut ? `缩小三维空间到 ${zoomOutTargetPercent}%` : `已达到最小缩放 ${Math.round(MAP_MIN_ZOOM * 100)}%`;
  const zoomInDescription = canZoomIn ? `放大三维空间到 ${zoomInTargetPercent}%` : `已达到最大缩放 ${Math.round(MAP_MAX_ZOOM * 100)}%`;
  const resetViewDescription = viewIsDefault ? "三维空间已是默认等距视角" : "重置三维空间到默认等距视角";
  const densityNote =
    hiddenMapNodeCount > 0
      ? `为保持流畅，当前显示 ${formatCount(visibleMapNodes.length)} / ${formatCount(mapNodes.length)} 个节点；代表图会优先保留，隐藏的是部分成员点；${
          canZoomIn
            ? "放大后显示更多成员点。"
            : `已达到缩放上限，仍隐藏 ${formatCount(hiddenMapNodeCount)} 个节点；完整成员请在分组图谱中展开簇查看。`
        }`
      : "";

  useEffect(() => {
    setCamera(cameraForPreset("isometric"));
    setHoveredAssetId(null);
    setActiveAssetId(null);
    cancelPendingPointerMove();
  }, [activeJobId]);

  useLayoutEffect(() => {
    drawClusterSceneCanvas(pointCanvasRef.current, canvasDrawStateRef.current);
  }, [canvasNodes, clusterStateById, selectedClusterId]);

  useEffect(() => {
    const canvas = pointCanvasRef.current;
    if (!canvas) return;
    const redraw = () => drawClusterSceneCanvas(canvas, canvasDrawStateRef.current);
    if (typeof ResizeObserver === "function") {
      const observer = new ResizeObserver(redraw);
      observer.observe(canvas);
      return () => observer.disconnect();
    }
    window.addEventListener("resize", redraw);
    return () => window.removeEventListener("resize", redraw);
  }, [usePointCanvas]);

  useEffect(() => () => cancelPendingPointerMove(), []);

  function zoomBy(delta: number) {
    setCamera((current) => zoomClusterSceneCamera(current, delta));
  }

  function canvasNodeAt(clientX: number, clientY: number) {
    const canvas = pointCanvasRef.current;
    if (!canvas) return null;
    const bounds = canvas.getBoundingClientRect();
    return pickClusterSceneCanvasNode(canvasNodesRef.current, bounds, clientX, clientY);
  }

  function cancelPendingPointerMove() {
    pendingPointerMoveRef.current = null;
    if (pointerMoveFrameRef.current === null) return;
    cancelSceneAnimationFrame(pointerMoveFrameRef.current);
    pointerMoveFrameRef.current = null;
  }

  function schedulePointerMove(move: PendingScenePointerMove) {
    pendingPointerMoveRef.current = move;
    if (pointerMoveFrameRef.current !== null) return;
    pointerMoveFrameRef.current = requestSceneAnimationFrame(() => {
      pointerMoveFrameRef.current = null;
      const pending = pendingPointerMoveRef.current;
      pendingPointerMoveRef.current = null;
      if (!pending) return;
      if (pending.kind === "hover") {
        setHoveredAssetId(canvasNodeAt(pending.x, pending.y)?.asset_id || null);
        return;
      }
      const drag = dragRef.current;
      if (!drag || drag.pointerId !== pending.pointerId) return;
      const nextCamera = cameraForDragPosition(drag, pending.x, pending.y, pending.width, pending.height);
      if (nextCamera) setCamera(nextCamera);
    });
  }

  function handlePointerDown(event: PointerEvent<HTMLDivElement>) {
    if (typeof event.button === "number" && event.button !== 0) return;
    const mode = event.shiftKey || shiftPressedRef.current ? "pan" : "orbit";
    const x = Number.isFinite(event.clientX) ? event.clientX : 0;
    const y = Number.isFinite(event.clientY) ? event.clientY : 0;
    const candidateNode = usePointCanvas ? canvasNodeAt(x, y) : null;
    dragRef.current = {
      pointerId: event.pointerId,
      mode,
      x,
      y,
      camera,
      candidateNode,
      moved: false,
    };
    if (candidateNode) setHoveredAssetId(candidateNode.asset_id);
    setDragMode(mode);
    event.currentTarget.setPointerCapture?.(event.pointerId);
  }

  function handlePointerMove(event: PointerEvent<HTMLDivElement>) {
    const drag = dragRef.current;
    const x = Number.isFinite(event.clientX) ? event.clientX : drag?.x || 0;
    const y = Number.isFinite(event.clientY) ? event.clientY : drag?.y || 0;
    if (drag) {
      if (drag.pointerId !== event.pointerId) return;
      if (Math.hypot(x - drag.x, y - drag.y) >= SCENE_DRAG_THRESHOLD) drag.moved = true;
      schedulePointerMove({
        kind: "drag",
        pointerId: event.pointerId,
        x,
        y,
        width: Math.max(event.currentTarget.clientWidth, 480),
        height: Math.max(event.currentTarget.clientHeight, 320),
      });
      return;
    }
    if (!usePointCanvas || (event.target as HTMLElement | null)?.closest?.(".cluster-map-node")) return;
    schedulePointerMove({ kind: "hover", pointerId: event.pointerId, x, y, width: 1, height: 1 });
  }

  function stopDragging(event: PointerEvent<HTMLDivElement>) {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    const x = Number.isFinite(event.clientX) ? event.clientX : drag.x;
    const y = Number.isFinite(event.clientY) ? event.clientY : drag.y;
    const moved = drag.moved || Math.hypot(x - drag.x, y - drag.y) >= SCENE_DRAG_THRESHOLD;
    if (event.type === "pointerup" && moved) {
      const nextCamera = cameraForDragPosition(
        drag,
        x,
        y,
        Math.max(event.currentTarget.clientWidth, 480),
        Math.max(event.currentTarget.clientHeight, 320),
      );
      if (nextCamera) setCamera(nextCamera);
    }
    const clickedNode = event.type === "pointerup" && !moved ? drag.candidateNode : null;
    cancelPendingPointerMove();
    dragRef.current = null;
    setDragMode(null);
    if (event.currentTarget.hasPointerCapture?.(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
    if (clickedNode) {
      setHoveredAssetId(clickedNode.asset_id);
      openSceneNode(clickedNode);
    }
  }

  function handleWheel(event: WheelEvent<HTMLDivElement>) {
    event.preventDefault();
    const now = Date.now();
    if (now - lastWheelAtRef.current < 48) return;
    lastWheelAtRef.current = now;
    const magnitude = clampNumber(Math.abs(event.deltaY) / 800, 0.025, 0.15);
    zoomBy(event.deltaY < 0 ? magnitude : -magnitude);
  }

  function handleKeyboard(event: KeyboardEvent<HTMLDivElement>) {
    if (event.target !== event.currentTarget) return;
    if (event.key === "Shift") {
      shiftPressedRef.current = true;
      return;
    }
    if (event.key === "ArrowLeft" || event.key === "ArrowRight" || event.key === "ArrowUp" || event.key === "ArrowDown") {
      event.preventDefault();
      const yaw = event.key === "ArrowLeft" ? -6 : event.key === "ArrowRight" ? 6 : 0;
      const pitch = event.key === "ArrowUp" ? -5 : event.key === "ArrowDown" ? 5 : 0;
      setCamera((current) => orbitClusterSceneCamera(current, yaw, pitch));
      return;
    }
    if (event.key === "+" || event.key === "=") {
      event.preventDefault();
      zoomBy(0.15);
      return;
    }
    if (event.key === "-" || event.key === "_") {
      event.preventDefault();
      zoomBy(-0.15);
      return;
    }
    if (event.key === "0") {
      event.preventDefault();
      setCamera(cameraForPreset("isometric"));
    }
  }

  function handleKeyUp(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Shift") shiftPressedRef.current = false;
  }

  function clearTransientInteraction() {
    cancelPendingPointerMove();
    shiftPressedRef.current = false;
    dragRef.current = null;
    setDragMode(null);
  }

  function openSceneNode(node: ImageClusterMapNode) {
    setActiveAssetId(node.asset_id);
    if (node.cluster_id) onSelectCluster(node.cluster_id);
    else if (node.role === "singleton") onSelectCluster(null);
    if (node.role !== "representative" && node.asset) onOpenAsset(node.asset);
  }

  return (
    <section className="cluster-map-panel cluster-scene-panel" aria-label="三维聚类空间">
      <header className="cluster-map-header cluster-scene-header">
        <div>
          <strong>
            <Axis3D size={18} />
            三维聚类空间
          </strong>
          <span>
            {imageClusterMapMethodLabel(result.map_layout?.method)} · {formatCount(mapNodes.length)} 个节点 · {isPlanarCompatibility ? "兼容二维平面" : "X / Y / Z 三轴相似度布局"}
          </span>
          {isPlanarCompatibility && (
            <span className="cluster-scene-compat-note">这是旧版二维结果，已放在 Z 轴中间平面；重新分析可生成真实三维布局。</span>
          )}
          {hiddenMapNodeCount > 0 && (
            <span className="cluster-map-density-note">{densityNote}</span>
          )}
          {!selectedCluster && <span className="cluster-map-help-note">拖动空白处旋转空间；点击代表图选择簇，点击成员点打开图片。</span>}
          {selectedCluster && (
            <span className="cluster-map-selected-note" role="status" aria-live="polite">
              已选 {selectedCluster.label} · {formatCount(selectedCluster.size)} 张
              {selectedCluster.average_similarity !== null && selectedCluster.average_similarity !== undefined
                ? ` · 平均相似 ${formatPercent(selectedCluster.average_similarity)}`
                : ""}
            </span>
          )}
        </div>
        <div className="cluster-scene-toolbar">
          <div className="cluster-scene-presets" aria-label="三维视角预设">
            {CAMERA_PRESETS.map((preset) => {
              const presetCamera = cameraForPreset(preset.value);
              return (
                <button
                  key={preset.value}
                  className={cameraMatches(camera, presetCamera) ? "active" : ""}
                  aria-pressed={cameraMatches(camera, presetCamera)}
                  title={preset.title}
                  onClick={() => setCamera(presetCamera)}
                >
                  {preset.value === "isometric" ? <Box size={14} /> : preset.value === "front" ? <Compass size={14} /> : null}
                  {preset.label}
                </button>
              );
            })}
          </div>
          <div className="cluster-map-controls" aria-label="三维空间缩放">
            <button onClick={() => zoomBy(-0.15)} aria-label={zoomOutDescription} title={zoomOutDescription} disabled={!canZoomOut}>
              <Minus size={15} />
            </button>
            <span>{Math.round(camera.zoom * 100)}%</span>
            <button onClick={() => zoomBy(0.15)} aria-label={zoomInDescription} title={zoomInDescription} disabled={!canZoomIn}>
              <Plus size={15} />
            </button>
            <button
              onClick={() => setCamera(cameraForPreset("isometric"))}
              aria-label={resetViewDescription}
              title={resetViewDescription}
              disabled={viewIsDefault}
            >
              <RotateCcw size={14} />
              重置
            </button>
          </div>
        </div>
      </header>
      <div
        className={`cluster-map-canvas cluster-scene-canvas${dragMode ? ` dragging-${dragMode}` : ""}`}
        role="group"
        aria-label="三维场景交互区"
        aria-describedby="cluster-scene-instructions"
        tabIndex={0}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={stopDragging}
        onPointerCancel={stopDragging}
        onPointerLeave={() => {
          if (dragRef.current) return;
          cancelPendingPointerMove();
          setHoveredAssetId(null);
        }}
        onLostPointerCapture={clearTransientInteraction}
        onWheel={handleWheel}
        onKeyDown={handleKeyboard}
        onKeyUp={handleKeyUp}
        onBlur={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget)) clearTransientInteraction();
        }}
      >
        <div className="cluster-map-layer cluster-scene-layer">
          <svg className="cluster-scene-guides" aria-hidden="true">
            {projectedGuides.map((guide) => (
              <line
                key={guide.id}
                className={guide.kind}
                x1={`${guide.startProjection.x * 100}%`}
                y1={`${guide.startProjection.y * 100}%`}
                x2={`${guide.endProjection.x * 100}%`}
                y2={`${guide.endProjection.y * 100}%`}
              />
            ))}
          </svg>
          <svg className="cluster-map-edges cluster-scene-edges" aria-hidden="true">
            {visibleEdges.map((edge) => {
              const source = projectedNodeById.get(edge.source_asset_id);
              const target = projectedNodeById.get(edge.target_asset_id);
              if (!source || !target) return null;
              const edgeSelected = Boolean(selectedClusterId && edge.cluster_id === selectedClusterId);
              const edgeDimmed = Boolean(selectedClusterId && edge.cluster_id !== selectedClusterId);
              return (
                <line
                  key={`${edge.source_asset_id}-${edge.target_asset_id}`}
                  className={edgeSelected ? "selected" : edgeDimmed ? "dimmed" : ""}
                  x1={`${source.projection.x * 100}%`}
                  y1={`${source.projection.y * 100}%`}
                  x2={`${target.projection.x * 100}%`}
                  y2={`${target.projection.y * 100}%`}
                  style={{ opacity: edgeDimmed ? 0.06 : clampNumber(edge.similarity * 0.68, 0.16, 0.7) }}
                />
              );
            })}
          </svg>
          {usePointCanvas && (
            <canvas
              ref={pointCanvasRef}
              className="cluster-scene-point-canvas"
              data-testid="cluster-scene-point-canvas"
              data-node-count={canvasNodes.length}
              aria-hidden="true"
            />
          )}
          <div
            className="cluster-map-node-layer cluster-scene-node-layer"
            data-render-strategy={usePointCanvas ? "hybrid-canvas" : "accessible-dom"}
          >
            {domNodes.map((node) => (
              <SceneNodeButton
                key={node.asset_id}
                node={node}
                selected={Boolean(node.cluster_id && node.cluster_id === selectedClusterId)}
                dimmed={Boolean(selectedClusterId && node.cluster_id !== selectedClusterId)}
                clusterLabel={node.cluster_id ? clusterLabelById.get(node.cluster_id) || node.cluster_id : "未成簇"}
                clusterState={node.cluster_id ? clusterStateById.get(node.cluster_id) : undefined}
                onOpen={openSceneNode}
                onHover={setHoveredAssetId}
              />
            ))}
          </div>
          {axisLabels.map((axis) => (
            <span
              key={axis.label}
              className={`cluster-scene-axis-label ${axis.className}`}
              style={{ left: `${axis.projection.x * 100}%`, top: `${axis.projection.y * 100}%` }}
              aria-hidden="true"
            >
              {axis.label}
            </span>
          ))}
        </div>
        <div className="cluster-scene-depth-legend" aria-hidden="true">
          <span>远</span>
          <i />
          <span>近</span>
        </div>
        <p id="cluster-scene-instructions" className="cluster-scene-instructions">
          拖动旋转 · Shift + 拖动平移 · 滚轮缩放 · 方向键微调 · 0 重置
        </p>
        {hoveredNode && (
          <div className="cluster-scene-hover-card" aria-hidden="true">
            <span>{hoveredNode.cluster_id ? clusterLabelById.get(hoveredNode.cluster_id) || "相似簇" : "未成簇"}</span>
            <strong>{hoveredNode.asset ? assetTitle(hoveredNode.asset) : hoveredNode.asset_id}</strong>
            <em>
              深度 Z {hoveredNode.z.toFixed(2)}
              {hoveredNode.similarity_to_representative !== null && hoveredNode.similarity_to_representative !== undefined
                ? ` · 相似 ${formatPercent(hoveredNode.similarity_to_representative)}`
                : ""}
            </em>
          </div>
        )}
      </div>
    </section>
  );
}

function cameraForDragPosition(drag: SceneDrag, x: number, y: number, width: number, height: number) {
  const deltaX = x - drag.x;
  const deltaY = y - drag.y;
  if (Math.hypot(deltaX, deltaY) < SCENE_DRAG_THRESHOLD) return null;
  if (drag.mode === "orbit") return orbitClusterSceneCamera(drag.camera, deltaX * 0.34, deltaY * 0.3);
  return panClusterSceneCamera(drag.camera, deltaX / Math.max(1, width), deltaY / Math.max(1, height));
}

function SceneNodeButton({
  node,
  selected,
  dimmed,
  clusterLabel,
  clusterState,
  onOpen,
  onHover,
}: {
  node: ClusterSceneProjectedNode;
  selected: boolean;
  dimmed: boolean;
  clusterLabel: string;
  clusterState?: { status: string | null; reviewed: boolean };
  onOpen: (node: ImageClusterMapNode) => void;
  onHover: (assetId: string | null) => void;
}) {
  const asset = node.asset || null;
  const title = asset ? assetTitle(asset) : node.asset_id;
  const roleLabel = node.role === "representative" ? "代表图" : node.role === "singleton" ? "未成簇" : "成员";
  const similarityLabel =
    node.similarity_to_representative !== null && node.similarity_to_representative !== undefined
      ? `，相似度 ${formatPercent(node.similarity_to_representative)}`
      : "";
  const actionLabel = node.role === "representative" ? "选择此簇" : "打开图片";
  const className = [
    "cluster-map-node",
    "cluster-scene-node",
    node.role,
    clusterState?.status ? `status-${clusterState.status}` : "",
    clusterState?.reviewed ? "reviewed" : "",
    selected ? "selected" : "",
    dimmed ? "dimmed" : "",
  ]
    .filter(Boolean)
    .join(" ");
  const style = {
    left: `${node.projection.x * 100}%`,
    top: `${node.projection.y * 100}%`,
    zIndex: Math.round(node.projection.depth * 1000) + (node.role === "representative" ? 1200 : 0) + (selected ? 2400 : 0),
    opacity: dimmed ? 0.16 : clampNumber(0.56 + node.projection.depth * 0.44, 0.56, 1),
    "--scene-depth-scale": String(node.projection.scale),
  } as CSSProperties;

  return (
    <button
      className={className}
      style={style}
      title={`${clusterLabel} · ${title}${similarityLabel ? ` · ${similarityLabel.replace("，", "")}` : ""} · ${actionLabel}`}
      aria-label={`${clusterLabel}，${roleLabel} ${title}${similarityLabel}，深度 ${Math.round(node.z * 100)}%，${actionLabel}`}
      onPointerDown={(event) => event.stopPropagation()}
      onClick={() => onOpen(node)}
      onMouseEnter={() => onHover(node.asset_id)}
      onMouseLeave={() => onHover(null)}
      onFocus={() => onHover(node.asset_id)}
      onBlur={() => onHover(null)}
    >
      {node.role === "representative" && asset ? (
        <ThumbnailPreview asset={asset} />
      ) : (
        <span className="cluster-scene-point-visual">{node.role === "singleton" ? "·" : ""}</span>
      )}
    </button>
  );
}

function buildSceneGuides(): SceneGuideSegment[] {
  const segments: SceneGuideSegment[] = [];
  const corners: ScenePoint3D[] = [
    { x: 0, y: 0, z: 0 },
    { x: 1, y: 0, z: 0 },
    { x: 0, y: 1, z: 0 },
    { x: 1, y: 1, z: 0 },
    { x: 0, y: 0, z: 1 },
    { x: 1, y: 0, z: 1 },
    { x: 0, y: 1, z: 1 },
    { x: 1, y: 1, z: 1 },
  ];
  const edgeIndexes = [
    [0, 1],
    [0, 2],
    [0, 4],
    [1, 3],
    [1, 5],
    [2, 3],
    [2, 6],
    [3, 7],
    [4, 5],
    [4, 6],
    [5, 7],
    [6, 7],
  ];
  edgeIndexes.forEach(([start, end], index) => {
    segments.push({ id: `cube-${index}`, start: corners[start], end: corners[end], kind: "cube" });
  });
  for (let index = 1; index < 5; index += 1) {
    const value = index / 5;
    segments.push({ id: `grid-x-${index}`, start: { x: value, y: 1, z: 0 }, end: { x: value, y: 1, z: 1 }, kind: "grid" });
    segments.push({ id: `grid-z-${index}`, start: { x: 0, y: 1, z: value }, end: { x: 1, y: 1, z: value }, kind: "grid" });
  }
  segments.push({ id: "axis-x", start: { x: 0, y: 1, z: 0 }, end: { x: 1, y: 1, z: 0 }, kind: "axis-x" });
  segments.push({ id: "axis-y", start: { x: 0, y: 1, z: 0 }, end: { x: 0, y: 0, z: 0 }, kind: "axis-y" });
  segments.push({ id: "axis-z", start: { x: 0, y: 1, z: 0 }, end: { x: 0, y: 1, z: 1 }, kind: "axis-z" });
  return segments;
}

function requestSceneAnimationFrame(callback: FrameRequestCallback) {
  if (typeof window.requestAnimationFrame === "function") return window.requestAnimationFrame(callback);
  return window.setTimeout(() => callback(performance.now()), 16);
}

function cancelSceneAnimationFrame(frameId: number) {
  if (typeof window.cancelAnimationFrame === "function") {
    window.cancelAnimationFrame(frameId);
    return;
  }
  window.clearTimeout(frameId);
}
