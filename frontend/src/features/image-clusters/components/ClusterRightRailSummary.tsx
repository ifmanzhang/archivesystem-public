import { GitBranch } from "lucide-react";
import { PanelHeader } from "../../../components/PanelHeader";
import { ThumbnailPreview } from "../../../components/ThumbnailPreview";
import type {
  ImageClusterFeatureAvailability,
  ImageClusterGroup,
  ImageClusterSimilarityPreset,
  ImageClusterSimilarityWeights,
  ImageClusterTightness,
} from "../models";
import { formatDate } from "../../../utils/formatting";
import { assetTitle } from "../../../utils/gallery";
import {
  activeImageClusterPhaseLabel,
  activeImageClusterProgressText,
  imageClusterAlgorithmLabel,
  imageClusterPreviewFormatDistribution,
  imageClusterPreviewFormats,
  imageClusterPreviewShotRange,
  imageClusterTightnessLabel,
} from "../utils/formatting";
import {
  IMAGE_CLUSTER_SIMILARITY_PRESET_LABELS,
  IMAGE_CLUSTER_SIMILARITY_PRESET_WEIGHTS,
  IMAGE_CLUSTER_SIMILARITY_WEIGHT_KEYS,
} from "../utils/similarity";
import type { ClusterRightRailSummaryProps } from "../presentationContracts";

type ImageClusterWeightKey = (typeof IMAGE_CLUSTER_SIMILARITY_WEIGHT_KEYS)[number];
const IMAGE_CLUSTER_SIMILARITY_PRESET_OPTIONS = Object.keys(IMAGE_CLUSTER_SIMILARITY_PRESET_LABELS) as ImageClusterSimilarityPreset[];

export function ClusterRightRailSummary({ imageClusters }: ClusterRightRailSummaryProps) {
  const result = imageClusters.clusterBusy ? null : imageClusters.clusterResult;
  const job = imageClusters.clusterBusy ? imageClusters.clusterJob : result?.job || imageClusters.clusterJob;
  const selectedCluster = result?.clusters.find((cluster) => cluster.cluster_id === imageClusters.selectedClusterId) || null;
  const phase = activeImageClusterPhaseLabel(job);
  const progress = activeImageClusterProgressText(job);
  const displayedTightness = result?.tightness || job?.tightness || imageClusters.clusterTightness;
  const jobActive = job?.status === "created" || job?.status === "running" || job?.status === "pausing" || job?.status === "paused" || job?.status === "cancelling";
  const totalImages = result?.total_images ?? job?.total_images ?? 0;
  const vectorImages = result?.vector_images ?? job?.vector_images ?? 0;
  const missingVectors = result?.missing_vectors ?? job?.missing_vectors ?? 0;
  const pendingResultStats = jobActive && !result;
  const clusterCountText = pendingResultStats ? "计算中" : formatCount(result?.cluster_count ?? job?.cluster_count ?? 0);
  const singletonCountText = pendingResultStats ? "计算中" : formatCount(result?.singleton_images ?? job?.singleton_images ?? 0);
  return (
    <div className="right-panel-content cluster-right-summary">
      <PanelHeader icon={<GitBranch size={15} />} title="聚类图谱" />
      <section className="cluster-right-card" role={jobActive ? "status" : undefined} aria-live={jobActive ? "polite" : undefined}>
        <strong>{jobStatusLabel(job?.status)}</strong>
        <p className="muted">{result?.scope_label || "按当前图库范围聚合相似图片。分析结果只读，不移动、不删除原始文件。"}</p>
      </section>
      <ClusterSimilaritySettings imageClusters={imageClusters} />
      <section className="cluster-right-card">
        <strong>结果摘要</strong>
        <div className="cluster-right-metrics">
          <div>
            <span>参与聚类</span>
            <strong>{formatCount(vectorImages)}</strong>
          </div>
          <div>
            <span>相似簇</span>
            <strong>{clusterCountText}</strong>
          </div>
          <div>
            <span>未成簇</span>
            <strong>{singletonCountText}</strong>
          </div>
          <div>
            <span>缺向量</span>
            <strong>{formatCount(missingVectors)}</strong>
          </div>
        </div>
      </section>
      <section className="cluster-right-card">
        <strong>分析设置</strong>
        <div className="cluster-right-list">
          {phase && (
            <div>
              <span>阶段</span>
              <strong>{phase}</strong>
            </div>
          )}
          {progress && (
            <div>
              <span>进度</span>
              <strong>{progress}</strong>
            </div>
          )}
          <div>
            <span>算法</span>
            <strong>{imageClusterAlgorithmLabel(result?.algorithm_mode || job?.algorithm_mode)}</strong>
          </div>
          <div>
            <span>松紧</span>
            <strong>{imageClusterTightnessLabel(displayedTightness)}</strong>
          </div>
          {result?.generated_at && (
            <div>
              <span>生成时间</span>
              <strong>{formatDate(result.generated_at)}</strong>
            </div>
          )}
        </div>
      </section>
      {result?.stale && (
        <section className="cluster-right-card">
          <strong>结果可能已过期</strong>
          <p className="muted">这个临时结果已超过 24 小时；如果目录或筛选有变化，建议按当前设置重新分析。</p>
          {result.generated_at && <p className="muted">过期结果生成时间：{formatDate(result.generated_at)}</p>}
          <p className="muted">重新分析只会重新计算图谱，不会移动、删除或标记任何素材。</p>
        </section>
      )}
      {selectedCluster ? (
        <SelectedClusterSummary cluster={selectedCluster} />
      ) : result?.clusters.length ? (
        <section className="cluster-right-card">
          <strong>当前簇</strong>
          <p className="muted">在分组图谱或三维空间中选择一个簇后，这里会显示代表图、相似度和预览范围。</p>
        </section>
      ) : null}
      {job?.status === "failed" && job.error_message && (
        <section className="cluster-right-card">
          <strong>错误</strong>
          <p className="muted">{job.error_message}</p>
        </section>
      )}
      {missingVectors > 0 && (
        <section className="cluster-right-card">
          <strong>缺向量</strong>
          <p className="muted">
            本次实际参与 {formatCount(vectorImages)} / {formatCount(totalImages)} 张；补齐向量后可把剩余 {formatCount(missingVectors)} 张纳入下一次分析。
          </p>
          <p className="muted">这 {formatCount(missingVectors)} 张没有进入当前相似簇和三维空间；需要完整覆盖时，请在中间栏生成缺失向量后重新分析。</p>
          <p className="muted">生成缺失向量只会补建索引向量，不会移动、删除或标记素材。</p>
        </section>
      )}
      {result?.warnings?.length ? (
        <section className="cluster-right-card">
          <strong>聚类提示 · {formatCount(result.warnings.length)} 条</strong>
          <ul className="cluster-right-warning-list">
            {result.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}

function ClusterSimilaritySettings({ imageClusters }: ClusterRightRailSummaryProps) {
  const preset = imageClusters.clusterSimilarityPreset || "balanced_visual";
  const customWeights = imageClusters.clusterSimilarityWeights || null;
  const effectiveWeights = { ...IMAGE_CLUSTER_SIMILARITY_PRESET_WEIGHTS[preset], ...(customWeights || {}) };
  const result = imageClusters.clusterBusy ? null : imageClusters.clusterResult;
  const missingVectors = result?.missing_vectors ?? imageClusters.clusterJob?.missing_vectors ?? 0;
  const activeWeightedFeatureCount = countActiveWeightedFeatures(result?.weighted_similarity_summary?.normalized_weights);
  const settingsChanged = Boolean(result?.similarity_profile && !similarityProfileMatchesCurrentSettings(result.similarity_profile.preset, result.similarity_profile.weights, preset, effectiveWeights));

  function updateWeight(key: ImageClusterWeightKey, value: string) {
    const next: ImageClusterSimilarityWeights = { ...effectiveWeights };
    next[key] = Math.max(0, Number(value) || 0);
    imageClusters.setClusterSimilarityWeights(next);
  }

  return (
    <section className="cluster-right-card cluster-similarity-settings">
      <strong>相似度设置</strong>
      <label>
        <span>预设</span>
        <select
          value={preset}
          disabled={imageClusters.clusterBusy}
          onChange={(event) => imageClusters.setClusterSimilarityPreset(event.target.value as ImageClusterSimilarityPreset)}
        >
          {IMAGE_CLUSTER_SIMILARITY_PRESET_OPTIONS.map((option) => (
            <option key={option} value={option}>
              {IMAGE_CLUSTER_SIMILARITY_PRESET_LABELS[option]}
            </option>
          ))}
        </select>
      </label>
      <label>
        <span>松紧</span>
        <select
          value={imageClusters.clusterTightness}
          disabled={imageClusters.clusterBusy}
          onChange={(event) => {
            void imageClusters.setClusterTightnessAndRestart(event.target.value as ImageClusterTightness);
          }}
        >
          <option value="strict">严格</option>
          <option value="standard">标准</option>
          <option value="loose">宽松</option>
        </select>
      </label>
      <div className="cluster-right-list compact">
        {settingsChanged && (
          <div>
            <span>当前结果</span>
            <strong>设置已变更</strong>
          </div>
        )}
        <div>
          <span>缺向量</span>
          <strong>{formatCount(missingVectors)}</strong>
        </div>
        <div>
          <span>大范围</span>
          <strong>超过 3,000 张会确认</strong>
        </div>
        {activeWeightedFeatureCount > 0 && (
          <div>
            <span>参与加权</span>
            <strong>{formatCount(activeWeightedFeatureCount)} 项特征</strong>
          </div>
        )}
      </div>
      <details>
        <summary>高级权重</summary>
        <div className="cluster-weight-list">
          {IMAGE_CLUSTER_SIMILARITY_WEIGHT_KEYS.map((key) => (
            <label key={key}>
              <span>{imageClusterWeightLabel(key)}</span>
              <input
                min="0"
                max="100"
                type="number"
                value={effectiveWeights[key]}
                disabled={imageClusters.clusterBusy}
                onChange={(event) => updateWeight(key, event.target.value)}
              />
            </label>
          ))}
        </div>
        <button onClick={() => imageClusters.setClusterSimilarityWeights(null)} disabled={imageClusters.clusterBusy}>
          恢复此预设
        </button>
      </details>
      {result?.feature_availability?.length ? (
        <div className="cluster-feature-availability">
          {result.feature_availability.map((feature) => (
            <div key={feature.feature_id}>
              <span>{feature.label}</span>
              <strong>{featureAvailabilityLabel(feature)}</strong>
            </div>
          ))}
        </div>
      ) : null}
      {settingsChanged && <p className="muted">当前图谱仍是旧设置的结果；点击下方按钮才会按新设置重新分析。</p>}
      <button onClick={() => void imageClusters.refreshClusterAnalysis(imageClusters.clusterTightness)} disabled={imageClusters.clusterBusy}>
        按当前设置重新分析
      </button>
    </section>
  );
}

function SelectedClusterSummary({ cluster }: { cluster: ImageClusterGroup }) {
  const representative = cluster.preview_nodes.find((node) => node.role === "representative")?.asset || cluster.preview_nodes[0]?.asset || null;
  const formats = imageClusterPreviewFormatDistribution(cluster) || imageClusterPreviewFormats(cluster);
  const shotRange = imageClusterPreviewShotRange(cluster);
  const heading = cluster.label ? `当前簇 · ${cluster.label}` : "当前簇";
  const previewCount = cluster.preview_nodes.length;
  const hasNoPreviewNodes = previewCount === 0;
  const hasPartialPreview = previewCount > 0 && previewCount < cluster.size;
  const previewSimilarityRange = imageClusterPreviewSimilarityRange(cluster);
  return (
    <section className="cluster-right-card">
      <strong>{heading}</strong>
      {representative && (
        <div className="cluster-right-representative">
          <span className="cluster-right-thumb">
            <ThumbnailPreview asset={representative} />
          </span>
          <span>
            <small>代表图</small>
            <strong title={representative.relative_path}>{assetTitle(representative)}</strong>
            <small className="cluster-right-note">最接近本簇加权中心</small>
          </span>
        </div>
      )}
      <div className="cluster-right-list">
        <div>
          <span>图片</span>
          <strong>{formatCount(cluster.size)} 张</strong>
        </div>
        {representative?.relative_path && (
          <div className="cluster-right-path-row">
            <span>代表图路径</span>
            <strong className="cluster-right-path" title={representative.relative_path}>
              {representative.relative_path}
            </strong>
          </div>
        )}
        {hasPartialPreview && (
          <div>
            <span>摘要预览</span>
            <strong>
              {formatCount(previewCount)} / {formatCount(cluster.size)} 张
            </strong>
          </div>
        )}
        <div>
          <span>平均相似</span>
          <strong>{cluster.average_similarity !== null && cluster.average_similarity !== undefined ? formatPercent(cluster.average_similarity) : "未统计"}</strong>
        </div>
        <div>
          <span>最高相似</span>
          <strong>{cluster.max_similarity !== null && cluster.max_similarity !== undefined ? formatPercent(cluster.max_similarity) : "未统计"}</strong>
        </div>
        {previewSimilarityRange && (
          <div>
            <span>预览相似</span>
            <strong>{previewSimilarityRange}</strong>
          </div>
        )}
        <div>
          <span>相似连接</span>
          <strong>{formatCount(cluster.edge_count)} 条</strong>
        </div>
        {formats && (
          <div>
            <span>预览格式</span>
            <strong>{formats}</strong>
          </div>
        )}
        {shotRange && (
          <div>
            <span>预览日期</span>
            <strong>{shotRange}</strong>
          </div>
        )}
      </div>
      {hasNoPreviewNodes && <p className="muted cluster-right-preview-note">当前簇没有可展示的预览节点；完整成员请在中间栏展开此簇查看。</p>}
      {hasPartialPreview && <p className="muted cluster-right-preview-note">右侧只显示预览摘要，不是完整成员列表；完整成员请在中间栏展开此簇查看。</p>}
    </section>
  );
}

function imageClusterPreviewSimilarityRange(cluster: ImageClusterGroup) {
  const values = cluster.preview_nodes
    .map((node) => node.similarity_to_representative)
    .filter((value): value is number => typeof value === "number" && Number.isFinite(value));
  if (!values.length) return "";
  const min = Math.min(...values);
  const max = Math.max(...values);
  return formatPercent(min) === formatPercent(max) ? formatPercent(max) : `${formatPercent(min)} 至 ${formatPercent(max)}`;
}

function jobStatusLabel(status: string | undefined) {
  switch (status) {
    case "created":
    case "running":
    case "pausing":
    case "paused":
      return "正在分析";
    case "cancelling":
      return "正在取消";
    case "completed":
      return "分析完成";
    case "failed":
      return "分析失败";
    default:
      return "尚未分析";
  }
}

function formatPercent(value: number) {
  return `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%`;
}

function imageClusterWeightLabel(key: ImageClusterWeightKey) {
  switch (key) {
    case "openclip":
      return "OpenCLIP";
    case "dinov2":
      return "DINOv2";
    case "color":
      return "颜色";
    case "near_duplicate_hash":
      return "近重复";
    case "composition_edges":
      return "构图";
    case "crop_local":
      return "裁切局部";
    case "texture":
      return "纹理";
    case "exif_time_device":
      return "时间/设备";
    default:
      return key;
  }
}

function featureAvailabilityLabel(feature: ImageClusterFeatureAvailability) {
  const availableImages = Math.max(0, Number(feature.available_images || 0));
  const missingImages = Math.max(0, Number(feature.missing_images || 0));
  if (availableImages > 0 && missingImages > 0) {
    return `可用 ${formatCount(availableImages)} / 缺 ${formatCount(missingImages)}`;
  }
  if (availableImages > 0) {
    return `可用 ${formatCount(availableImages)}`;
  }
  if (missingImages > 0) {
    return `缺失 ${formatCount(missingImages)}`;
  }
  return feature.available ? "可用" : "缺失";
}

function countActiveWeightedFeatures(normalizedWeights: Record<string, number> | null | undefined) {
  return Object.values(normalizedWeights || {}).filter((value) => Number(value) > 0).length;
}

function similarityProfileMatchesCurrentSettings(
  resultPreset: ImageClusterSimilarityPreset,
  resultWeights: Required<ImageClusterSimilarityWeights>,
  currentPreset: ImageClusterSimilarityPreset,
  currentWeights: Required<ImageClusterSimilarityWeights>,
) {
  if (resultPreset !== currentPreset) return false;
  return IMAGE_CLUSTER_SIMILARITY_WEIGHT_KEYS.every((key) => resultWeights[key] === currentWeights[key]);
}


function formatCount(value: number | null | undefined) {
  return (value || 0).toLocaleString();
}
