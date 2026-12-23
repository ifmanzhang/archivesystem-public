import type { ImageClustersController } from "../hooks/useImageClusters";
import type { ImageClusterWorkspaceProps } from "../presentationContracts";
import { ClusterWorkbench } from "./ClusterWorkbench";

export function ImageClusterWorkspace({ imageClusters, onBackToGrid, onOpenAsset }: ImageClusterWorkspaceProps) {
  return (
    <>
      <ClusterWorkbench
        result={imageClusters.clusterResult}
        job={imageClusters.clusterJob}
        busy={imageClusters.clusterBusy}
        error={imageClusters.clusterError}
        tightness={imageClusters.clusterTightness}
        expandedClusterIds={imageClusters.expandedClusterIds}
        clusterPages={imageClusters.clusterPages}
        singletonPage={imageClusters.singletonPage}
        selectedClusterId={imageClusters.selectedClusterId}
        onTightnessChange={imageClusters.setClusterTightnessAndRestart}
        onRefresh={() => imageClusters.refreshClusterAnalysis()}
        onBackToGrid={onBackToGrid}
        onOpenAsset={onOpenAsset}
        onLoadClusterPage={imageClusters.loadClusterPage}
        onLoadSingletonPage={imageClusters.loadSingletonPage}
        onToggleCluster={imageClusters.toggleClusterExpanded}
        onSelectCluster={imageClusters.setSelectedClusterId}
        onBackfillMissingVectors={imageClusters.backfillMissingVectorsForCurrentScope}
        onReloadResult={() => {
          const jobId = imageClusters.clusterResult?.job.job_id || imageClusters.clusterJob?.job_id;
          return jobId ? imageClusters.refreshClusterJob(jobId) : null;
        }}
      />
      {imageClusters.clusterDecisionDialog && (
        <ClusterDecisionDialog
          decision={imageClusters.clusterDecisionDialog}
          onGenerateMissingVectors={() => {
            void imageClusters.resolveMissingVectorDecision("generate");
          }}
          onSkipMissingVectors={() => {
            void imageClusters.resolveMissingVectorDecision("skip");
          }}
          onUseDegradedLargeScope={() => {
            void imageClusters.resolveLargeScopeDecision("degraded");
          }}
          onUseFullLargeScope={() => {
            void imageClusters.resolveLargeScopeDecision("full");
          }}
          onCancel={imageClusters.cancelClusterDecision}
        />
      )}
    </>
  );
}

function ClusterDecisionDialog({
  decision,
  onGenerateMissingVectors,
  onSkipMissingVectors,
  onUseDegradedLargeScope,
  onUseFullLargeScope,
  onCancel,
}: {
  decision: ImageClustersController["clusterDecisionDialog"];
  onGenerateMissingVectors: () => void;
  onSkipMissingVectors: () => void;
  onUseDegradedLargeScope: () => void;
  onUseFullLargeScope: () => void;
  onCancel: () => void;
}) {
  if (!decision) return null;
  const isMissingVector = decision.kind === "missing_vectors";
  return (
    <div className="cluster-decision-backdrop" role="presentation">
      <section className="cluster-decision-dialog" role="dialog" aria-modal="true" aria-label={isMissingVector ? "缺向量处理" : "大范围计算"}>
        <div>
          <strong>{isMissingVector ? "当前范围有缺失向量" : "当前范围图片较多"}</strong>
          <p className="muted">
            {isMissingVector
              ? `${decision.missingVectors.toLocaleString()} 张图片缺少当前相似度配置需要的向量。可以先生成向量，也可以跳过缺失模型继续分析。`
              : `${decision.totalImages.toLocaleString()} 张图片将参与分析。两种模式都使用内存安全的分块计算；高精度模式会使用更多空间锚点，耗时更长。`}
          </p>
        </div>
        <div className="cluster-decision-actions">
          {isMissingVector ? (
            <>
              <button onClick={onGenerateMissingVectors}>生成缺失向量</button>
              <button onClick={onSkipMissingVectors}>跳过缺失模型</button>
            </>
          ) : (
            <>
              <button onClick={onUseDegradedLargeScope}>快速分块</button>
              <button onClick={onUseFullLargeScope}>高精度分块</button>
            </>
          )}
          <button onClick={onCancel}>取消</button>
        </div>
      </section>
    </div>
  );
}
