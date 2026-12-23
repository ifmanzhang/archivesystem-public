import { useEffect, useState } from "react";
import { Info, PanelRight, SlidersHorizontal, Sparkles, Tags, X } from "lucide-react";
import { assetsApi, videoApi, searchApi } from "../api";
import type { Asset, CollectionInfo, VideoLutStatus } from "../types";
import { formatBytes, formatExifSummary } from "../utils/formatting";
import { basename } from "../utils/gallery";
import type { ImageLoupeController } from "../hooks/useImageLoupeAdjustments";
import { ImageAdjustmentPanel } from "./ImageAdjustmentPanel";
import { PanelHeader } from "./PanelHeader";
import { ThumbnailPreview } from "./ThumbnailPreview";
import type { VideoStageName } from "./VideoImportControls";

export function InspectorPanel({
  asset,
  collections,
  hidePreview = false,
  loupeActive = false,
  imageLoupe,
  imageAdjustmentCopyTargetCount = 0,
  thumbnailReloadToken,
  collapsed,
  showSimilarAction,
  onResizeStart,
  onToggleCollapsed,
  onClose,
  onSimilar,
  onSaved,
  onCopyImageAdjustmentsToVisible,
}: {
  asset: Asset | null;
  collections: CollectionInfo[];
  hidePreview?: boolean;
  loupeActive?: boolean;
  imageLoupe?: ImageLoupeController | null;
  imageAdjustmentCopyTargetCount?: number;
  thumbnailReloadToken: number;
  collapsed: boolean;
  showSimilarAction: boolean;
  onResizeStart?: (event: React.MouseEvent<HTMLButtonElement>) => void;
  onToggleCollapsed: () => void;
  onClose: () => void;
  onSimilar: (asset: Asset) => void;
  onSaved: (asset: Asset) => void;
  onCopyImageAdjustmentsToVisible?: () => Promise<void> | void;
}) {
  const [tagText, setTagText] = useState("");
  const [, setVideoShots] = useState<Array<Record<string, unknown>>>([]);
  const [videoBusy, setVideoBusy] = useState(false);
  const [videoLutStatus, setVideoLutStatus] = useState<VideoLutStatus | null>(null);
  const [selectedLutFile, setSelectedLutFile] = useState("");
  const [panelMode, setPanelMode] = useState<"info" | "adjust">("info");
  const canAdjustImage = Boolean(loupeActive && asset?.media_type === "image" && imageLoupe);

  useEffect(() => {
    setTagText(asset?.tags?.join(", ") || "");
  }, [asset?.asset_id]);

  useEffect(() => {
    if (!canAdjustImage) setPanelMode("info");
  }, [canAdjustImage, asset?.asset_id]);

  useEffect(() => {
    let cancelled = false;
    setVideoShots([]);
    setVideoLutStatus(null);
    setSelectedLutFile("");
    if (!asset || asset.media_type !== "video") return;
    setSelectedLutFile(asset.metadata?.manual_lut_file || "");
    videoApi.videoShots(asset.asset_id)
      .then((result) => {
        if (!cancelled) setVideoShots(result.shots as unknown as Array<Record<string, unknown>>);
      })
      .catch(() => {
        if (!cancelled) setVideoShots([]);
      });
    videoApi.videoLutStatus()
      .then((result) => {
        if (!cancelled) setVideoLutStatus(result);
      })
      .catch(() => {
        if (!cancelled) setVideoLutStatus(null);
      });
    return () => {
      cancelled = true;
    };
  }, [asset?.asset_id, asset?.media_type]);

  if (!asset) {
    return (
      <aside className={collapsed ? "right-panel muted-panel collapsed" : "right-panel muted-panel"}>
        <button
          className="collapse-strip rail-collapse-right"
          title={collapsed ? "展开右栏" : "收起右栏"}
          onClick={onToggleCollapsed}
          aria-label={collapsed ? "展开右栏" : "收起右栏"}
        />
        {onResizeStart && (
          <button
            className="rail-resize-handle rail-resize-right"
            title="拖动调整右栏宽度"
            onMouseDown={onResizeStart}
            aria-label="拖动调整右栏宽度"
          />
        )}
        <div className="right-panel-content">
          <PanelHeader icon={<PanelRight size={15} />} title="信息" />
          <p className="empty-copy">选择一张素材查看 EXIF、标签和索引状态。</p>
        </div>
      </aside>
    );
  }

  async function saveTags() {
    const tags = tagText.split(",").map((tag) => tag.trim()).filter(Boolean);
    onSaved(await assetsApi.setTags(asset!.asset_id, tags));
  }

  async function addToCollection(collectionId: string) {
    if (!collectionId) return;
    await searchApi.addToCollection(collectionId, asset!.asset_id);
  }

  async function runVideoAssetStage(stage: VideoStageName | "process") {
    if (!asset || asset.media_type !== "video") return;
    setVideoBusy(true);
    try {
      if (stage === "process") {
        await videoApi.processVideos({ asset_id: asset.asset_id });
      } else {
        await videoApi.processVideoStage(stage, { asset_id: asset.asset_id });
      }
      const shots = await videoApi.videoShots(asset.asset_id).catch(() => ({ shots: [] }));
      setVideoShots(shots.shots as unknown as Array<Record<string, unknown>>);
    } finally {
      setVideoBusy(false);
    }
  }

  async function saveVideoLut() {
    if (!asset || asset.media_type !== "video") return;
    onSaved(await videoApi.setVideoLut(asset.asset_id, selectedLutFile || null));
  }

  return (
    <aside className={collapsed ? "right-panel collapsed" : "right-panel"}>
      <button
        className="collapse-strip rail-collapse-right"
        title={collapsed ? "展开右栏" : "收起右栏"}
        onClick={onToggleCollapsed}
        aria-label={collapsed ? "展开右栏" : "收起右栏"}
      />
      {onResizeStart && (
        <button
          className="rail-resize-handle rail-resize-right"
          title="拖动调整右栏宽度"
          onMouseDown={onResizeStart}
          aria-label="拖动调整右栏宽度"
        />
      )}
      <div className="right-panel-content">
        <div className="detail-header">
          <div>
            <h2>{basename(asset.relative_path)}</h2>
            <span>{asset.root_name}</span>
          </div>
          <button title="关闭详情" onClick={onClose}>
            <X size={16} />
          </button>
        </div>
        {canAdjustImage && (
          <div className="loupe-panel-tabs" role="tablist" aria-label="图片查看器右栏模式">
            <button className={panelMode === "info" ? "active" : ""} onClick={() => setPanelMode("info")}>
              <Info size={15} />
              信息
            </button>
            <button className={panelMode === "adjust" ? "active" : ""} onClick={() => setPanelMode("adjust")}>
              <SlidersHorizontal size={15} />
              调整
            </button>
          </div>
        )}
        {canAdjustImage && panelMode === "adjust" && imageLoupe ? (
          <ImageAdjustmentPanel
            controller={imageLoupe}
            copyTargetCount={imageAdjustmentCopyTargetCount}
            onCopyToVisible={onCopyImageAdjustmentsToVisible}
          />
        ) : (
          <>
        {!hidePreview && asset.media_type === "video" ? (
          <div className="video-preview-card">
            <ThumbnailPreview asset={asset} large reloadToken={thumbnailReloadToken} />
            <button onClick={() => runVideoAssetStage("process")} disabled={videoBusy}>
              {videoBusy ? "处理中" : "生成/更新视频代理和镜头索引"}
            </button>
            <label>
              LUT
              <select value={selectedLutFile} onChange={(event) => setSelectedLutFile(event.target.value)}>
                <option value="">自动匹配 / 不强制</option>
                {(videoLutStatus?.luts || []).map((lut) => (
                  <option key={lut.file} value={lut.file}>
                    {lut.vendor ? `${lut.vendor} · ${lut.name}` : lut.name}
                  </option>
                ))}
              </select>
            </label>
            <button onClick={saveVideoLut}>保存 LUT 选择</button>
            <div className="exif-card">
              <strong>LUT 状态</strong>
              <span>{asset.metadata?.manual_lut_rule || asset.metadata?.lut_rule || asset.metadata?.lut_status || "unmatched"}</span>
              <span>
                proxy: {asset.metadata?.video_proxy_profile || "pending"} / decode {asset.metadata?.video_proxy_decode || "unknown"} / LUT{" "}
                {asset.metadata?.video_proxy_lut || "unknown"} / scale {asset.metadata?.video_proxy_scale || "unknown"} / encode{" "}
                {asset.metadata?.video_proxy_encode || "unknown"}
              </span>
              {asset.metadata?.video_proxy_fallback_errors && <span>fallback: {asset.metadata.video_proxy_fallback_errors}</span>}
              <span>{asset.metadata?.profile || asset.metadata?.gamma || asset.metadata?.transfer_characteristics || "无曲线/色域元数据"}</span>
            </div>
          </div>
        ) : (
          !hidePreview && <ThumbnailPreview asset={asset} large reloadToken={thumbnailReloadToken} />
        )}
        <dl className="metadata-list">
          <dt>路径</dt>
          <dd>{asset.relative_path}</dd>
          <dt>格式</dt>
          <dd>
            {asset.is_raw ? "RAW 图片" : asset.media_type} / {asset.file_format.toUpperCase()}
          </dd>
          <dt>大小</dt>
          <dd>{formatBytes(asset.size_bytes)}</dd>
          <dt>相机</dt>
          <dd>{[asset.camera_make, asset.camera_model].filter(Boolean).join(" ") || "未知"}</dd>
          <dt>镜头</dt>
          <dd>{asset.lens_model || "未知"}</dd>
          <dt>拍摄</dt>
          <dd>{asset.shot_at || "未知"}</dd>
          <dt>状态</dt>
          <dd>
            {asset.scan_status}
            {asset.scan_error ? ` · ${asset.scan_error}` : ""}
          </dd>
          <dt>模型</dt>
          <dd>{asset.embedding_status === "indexed" ? asset.embedding_model_id || asset.model_id || "已索引" : "未索引"}</dd>
        </dl>
        <div className={asset.embedding_status === "indexed" ? "embedding-card indexed" : "embedding-card missing"}>
          <Sparkles size={15} />
          <span>{asset.embedding_status === "indexed" ? "图片向量已生成" : "图片向量未生成"}</span>
        </div>
        {showSimilarAction && (
          <button className="primary inspector-similar-button" onClick={() => onSimilar(asset)}>
            <Sparkles size={15} />
            相似搜索
          </button>
        )}
        <div className="exif-card">
          <strong>核心 EXIF</strong>
          <span>{formatExifSummary(asset.metadata)}</span>
        </div>
        <label>
          标签
          <input value={tagText} onChange={(event) => setTagText(event.target.value)} placeholder="portrait, client, keep" />
        </label>
        <button className="primary" onClick={saveTags}>
          <Tags size={15} />
          保存标签
        </button>
        <select defaultValue="" onChange={(event) => addToCollection(event.target.value)}>
          <option value="">加入收藏集</option>
          {collections.map((collection) => (
            <option value={collection.collection_id} key={collection.collection_id}>
              {collection.name}
            </option>
          ))}
        </select>
          </>
        )}
      </div>
    </aside>
  );
}
