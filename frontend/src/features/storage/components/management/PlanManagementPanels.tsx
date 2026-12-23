import { formatDate } from "../../../../utils/formatting";
import type { CleanupPlan } from "../../models";
import {
  buildPathImpacts,
  formatCount,
  formatParameters,
  formatReviewBytes,
  impactCopyForPlan,
  impactKey,
  maintenanceDescription,
  planActionId,
  scopeDetail,
  scopeLabel,
  scopeStatus,
  typeLabel,
} from "./planManagementFormatting";
import type { PlanImpactCopy, PlanPathImpact, ReviewGroup, ReviewPlan } from "./planManagementFormatting";


export function DiagnosticPlanEmpty() {
  return (
    <section className="diagnostic-path-panel diagnostic-plan-empty">
      <header>
        <div>
          <strong>暂无执行计划</strong>
          <span>左侧选择一个可执行动作后，这里只显示该动作将处理的范围、数量和安全边界。</span>
        </div>
      </header>
      <div className="plan-path-empty">诊断检查已移到“概览”；这里不再展示只读体检结果。</div>
    </section>
  );
}

export function PlanImpactPanel({
  plan,
  selectedItemIds,
  onToggleItem,
}: {
  plan: ReviewPlan;
  selectedItemIds: string[];
  onToggleItem: (itemId: string, selected: boolean) => void;
}) {
  if (planActionId(plan) === "run_storage_maintenance") {
    return <MaintenanceImpactPanel plan={plan} />;
  }
  if (planActionId(plan) === "reset_model_cache") {
    return <ModelCacheImpactPanel plan={plan} copy={impactCopyForPlan(plan)} selectedItemIds={selectedItemIds} onToggleItem={onToggleItem} />;
  }
  return <PlanPathImpactPanel plan={plan} copy={impactCopyForPlan(plan)} />;
}

function MaintenanceImpactPanel({ plan }: { plan: ReviewPlan }) {
  const items = plan.matched_types || [];
  const samplePaths = plan.sample_paths || [];
  return (
    <section className="diagnostic-path-panel">
      <header>
        <div>
          <strong>即将处理的维护项</strong>
          <span>这是全局存储维护，不按素材路径清理；不会删除原始素材文件。</span>
        </div>
        <em>{formatCount(items.length)} 个维护项</em>
      </header>
      {items.length > 0 ? (
        <div className="maintenance-impact-list">
          <div className="maintenance-impact-head">
            <span>维护项</span>
            <span>处理内容</span>
            <span>数量与大小</span>
          </div>
          {items.map((item) => (
            <article className="maintenance-impact-row" key={item.type}>
              <strong>{typeLabel(item)}</strong>
              <span>{maintenanceDescription(item)}</span>
              <strong>
                {formatCount(item.items)} 项{item.bytes ? ` / ${formatReviewBytes(item.bytes)}` : ""}
              </strong>
            </article>
          ))}
        </div>
      ) : (
        <div className="plan-path-empty">当前维护计划没有需要处理的项目。</div>
      )}
      {samplePaths.length > 0 && (
        <section className="maintenance-sample-paths">
          <strong>相关缓存目录</strong>
          <ul>
            {samplePaths.slice(0, 6).map((path) => (
              <li key={path}>{path}</li>
            ))}
          </ul>
        </section>
      )}
    </section>
  );
}

function PlanPathImpactPanel({ plan, copy }: { plan: ReviewPlan; copy: PlanImpactCopy }) {
  const impacts = buildPathImpacts(plan);
  return (
    <section className="diagnostic-path-panel">
      <header>
        <div>
          <strong>{copy.title}</strong>
          <span>{copy.subtitle}</span>
        </div>
        <em>
          {formatCount(impacts.length)} {copy.countLabel}
        </em>
      </header>
      {impacts.length > 0 ? (
        <div className="plan-path-list">
          <div className="plan-path-head">
            <span>{copy.firstColumn}</span>
            <span>{copy.secondColumn}</span>
            <span>状态</span>
            <span>合计</span>
          </div>
          {impacts.map((impact) => (
            <article className="plan-path-row" key={impact.key}>
              <div className="plan-path-main">
                <strong>{impact.label}</strong>
                {impact.detail && <small>{impact.detail}</small>}
                <SampleImpactDetails impact={impact} assetTitle={copy.assetSampleTitle} artifactTitle={copy.artifactSampleTitle} />
              </div>
              <div className="plan-path-cache-list">
                {impact.typeTotals.map((item) => (
                  <span key={`${impact.key}-${item.type}`}>
                    {copy.compactTypeTotals ? "" : `${typeLabel(item)}: `}
                    {formatCount(item.items)}
                    {item.bytes ? ` / ${formatReviewBytes(item.bytes)}` : ""}
                  </span>
                ))}
              </div>
              <span className="plan-path-status">{impact.status}</span>
              <strong className="plan-path-total">
                {formatCount(impact.items)} 项{impact.bytes ? ` / ${formatReviewBytes(impact.bytes)}` : ""}
              </strong>
            </article>
          ))}
        </div>
      ) : (
        <div className="plan-path-empty">{copy.empty}</div>
      )}
    </section>
  );
}

function ModelCacheImpactPanel({
  plan,
  copy,
  selectedItemIds,
  onToggleItem,
}: {
  plan: ReviewPlan;
  copy: PlanImpactCopy;
  selectedItemIds: string[];
  onToggleItem: (itemId: string, selected: boolean) => void;
}) {
  const impacts = buildPathImpacts(plan);
  const groupsByKey = new Map<string, ReviewGroup>();
  (plan.matched_groups || []).forEach((group, index) => groupsByKey.set(impactKey(group, index), group));
  return (
    <section className="diagnostic-path-panel">
      <header>
        <div>
          <strong>{copy.title}</strong>
          <span>{copy.subtitle}</span>
        </div>
        <em>
          {formatCount(impacts.length)} {copy.countLabel}
        </em>
      </header>
      {impacts.length > 0 ? (
        <div className="model-cache-impact-grid">
          {impacts.map((impact) => (
            <ModelCacheImpactCard
              key={impact.key}
              impact={impact}
              group={groupsByKey.get(impact.key)}
              selected={isModelCacheImpactSelected(groupsByKey.get(impact.key), selectedItemIds)}
              onToggleItem={onToggleItem}
            />
          ))}
        </div>
      ) : (
        <div className="plan-path-empty">{copy.empty}</div>
      )}
    </section>
  );
}

function ModelCacheImpactCard({
  impact,
  group,
  selected,
  onToggleItem,
}: {
  impact: PlanPathImpact;
  group?: ReviewGroup;
  selected: boolean;
  onToggleItem: (itemId: string, selected: boolean) => void;
}) {
  const selectable = group?.selectable !== false && Boolean(group?.item_id);
  const parameterText = formatParameters(group?.parameter_count);
  const cacheFiles = group?.cache_files ?? impact.items;
  const cacheLinks = group?.cache_links || 0;
  const cachePath = group?.folder_path || impact.detail;
  return (
    <article className={["model-cache-impact-card", selected ? "selected" : "", selectable ? "" : "disabled"].filter(Boolean).join(" ")}>
      <header>
        <label className="model-cache-option">
          <input
            type="checkbox"
            checked={selected}
            disabled={!selectable}
            onChange={(event) => group?.item_id && onToggleItem(group.item_id, event.currentTarget.checked)}
          />
          <div>
            <strong>{impact.label}</strong>
          </div>
        </label>
        <span>{impact.status}</span>
      </header>
      <div className="model-cache-impact-stats">
        <div>
          <span>参数量</span>
          <strong>{parameterText}</strong>
        </div>
        <div>
          <span>缓存文件/链接</span>
          <strong>
            {formatCount(cacheFiles)} 项{cacheLinks ? `，含 ${formatCount(cacheLinks)} 个链接` : ""}
          </strong>
        </div>
        <div>
          <span>实际占用</span>
          <strong>{formatReviewBytes(impact.bytes)}</strong>
        </div>
        <div>
          <span>将执行</span>
          <strong>{selected ? "会删除" : "不删除"}</strong>
        </div>
      </div>
      <details className="model-cache-path">
        <summary>缓存位置</summary>
        <div>
          <strong>路径</strong>
          <span>{cachePath || "无缓存目录"}</span>
        </div>
        <p>内部 blob/ref/snapshot 是同一个 HuggingFace 缓存仓库结构，不作为单独清理项展示或选择。</p>
      </details>
    </article>
  );
}

function isModelCacheImpactSelected(group: ReviewGroup | undefined, selectedItemIds: string[]) {
  if (!group?.item_id) return false;
  return selectedItemIds.includes(group.item_id);
}

function SampleImpactDetails({
  impact,
  assetTitle,
  artifactTitle,
}: {
  impact: PlanPathImpact;
  assetTitle: string;
  artifactTitle: string;
}) {
  const artifactPaths = impact.sampleArtifactPaths.filter((path) => path !== impact.label && path !== impact.detail);
  if (!impact.sampleAssetPaths.length && !artifactPaths.length) return null;
  return (
    <details className="plan-sample-details">
      <summary>查看样例</summary>
      {impact.sampleAssetPaths.length > 0 && <SamplePathBlock title={assetTitle} items={impact.sampleAssetPaths} />}
      {artifactPaths.length > 0 && <SamplePathBlock title={artifactTitle} items={artifactPaths} />}
    </details>
  );
}


export function StorageCleanupTab({
  cleanupTypes,
  plan,
  onToggleType,
  onPlan,
  onExecute,
}: {
  cleanupTypes: string[];
  plan: CleanupPlan | null;
  onToggleType: (type: string) => void;
  onPlan: () => void;
  onExecute: () => void;
}) {
  return (
    <>
      <div className="storage-cleanup-panel">
        <div>
          <strong>清理类型</strong>
          <p className="muted">先生成计划，确认数量和大小后再执行。执行时仍会校验计划未过期。</p>
        </div>
        <div className="cleanup-type-list">
          {[
            ["thumbnails", "缩略图"],
            ["full_previews", "全分辨率预览"],
            ["adjusted_previews", "调整预览"],
            ["video_proxies", "视频代理"],
            ["video_keyframes", "视频关键帧"],
            ["embeddings", "向量/Qdrant points"],
            ["scan_jobs", "历史扫描任务"],
          ].map(([value, label]) => (
            <label className="storage-cleanup-option" key={value}>
              <input type="checkbox" checked={cleanupTypes.includes(value)} onChange={() => onToggleType(value)} />
              <span>{label}</span>
            </label>
          ))}
        </div>
        <div className="storage-actions">
          <button onClick={onPlan}>生成清理计划</button>
          <button className="danger" onClick={onExecute} disabled={!plan || plan.status !== "pending"}>
            执行确认计划
          </button>
        </div>
      </div>

      {plan && (
        <div className="cleanup-plan-card">
          <div className="plan-card-header">
            <strong>计划 {plan.status}</strong>
            <span>过期时间：{formatDate(plan.expires_at)}</span>
          </div>
          <PlanSummaryGrid
            items={[
              { label: "匹配素材", value: formatCount(plan.matched_assets) },
              { label: "派生文件", value: `${formatCount(plan.artifact_files)} 个 / ${formatReviewBytes(plan.artifact_bytes)}` },
              { label: "向量点", value: formatCount(plan.embedding_points) },
              { label: "历史任务", value: formatCount(plan.scan_jobs) },
              { label: "原始素材", value: plan.will_delete_original_media ? "会删除" : "不删除" },
            ]}
          />
          <PlanReviewDetails plan={plan} />
        </div>
      )}
    </>
  );
}


function PlanSummaryGrid({ items }: { items: Array<{ label: string; value: string }> }) {
  return (
    <div className="plan-summary-grid">
      {items.map((item) => (
        <div className="plan-summary-item" key={item.label}>
          <span>{item.label}</span>
          <strong>{item.value}</strong>
        </div>
      ))}
    </div>
  );
}

function PlanReviewDetails({ plan }: { plan: ReviewPlan }) {
  const groups = plan.matched_groups || [];
  const types = plan.matched_types || [];
  const safetyNotes = plan.safety_notes || [];
  if (!groups.length && !types.length && !safetyNotes.length) return null;
  return (
    <div className="plan-review-details">
      {types.length > 0 && (
        <section className="plan-review-section">
          <header>
            <strong>类型分布</strong>
            <span>按清理对象拆分，不包含原始素材文件。</span>
          </header>
          <table className="plan-review-table">
            <thead>
              <tr>
                <th>类型</th>
                <th>数量</th>
                <th>大小</th>
              </tr>
            </thead>
            <tbody>
              {types.map((item) => (
                <tr key={item.type}>
                  <td>{typeLabel(item)}</td>
                  <td>{formatCount(item.items)} 项</td>
                  <td>{formatReviewBytes(item.bytes)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      {groups.length > 0 && (
        <section className="plan-review-section">
          <header>
            <strong>影响范围</strong>
            <span>列出对应素材目录、缓存/索引对象和源文件夹状态。</span>
          </header>
          <div className="plan-scope-table">
            <div className="plan-scope-row plan-scope-head">
              <span>对象类型</span>
              <span>对应范围</span>
              <span>状态</span>
              <span>数量/大小</span>
            </div>
            {groups.slice(0, 12).map((group, index) => (
              <div className="plan-scope-row" key={`${group.type}-${group.root_id || group.collection || index}-${group.folder_path || ""}`}>
                <span className="plan-scope-kind">{group.type_label || group.type}</span>
                <div className="plan-scope-target">
                  <strong>{scopeLabel(group)}</strong>
                  {scopeDetail(group) && <small>{scopeDetail(group)}</small>}
                  <SamplePathDetails group={group} />
                </div>
                <span className="plan-scope-status">{scopeStatus(group)}</span>
                <strong className="plan-scope-count">
                  {formatCount(group.items)} 项{group.bytes ? ` / ${formatReviewBytes(group.bytes)}` : ""}
                </strong>
              </div>
            ))}
            {groups.length > 12 && <div className="plan-scope-more">还有 {groups.length - 12} 个范围未展开，执行仍会覆盖完整计划。</div>}
          </div>
        </section>
      )}
      {safetyNotes.length > 0 && (
        <section className="plan-review-section">
          <header>
            <strong>安全边界</strong>
          </header>
          <ul className="plan-safety-notes">
            {safetyNotes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function SamplePathDetails({ group }: { group: ReviewGroup }) {
  const assetPaths = group.sample_asset_paths || [];
  const artifactPaths = group.sample_artifact_paths || [];
  if (!assetPaths.length && !artifactPaths.length) return null;
  return (
    <details className="plan-sample-details">
      <summary>查看样例路径</summary>
      {assetPaths.length > 0 && <SamplePathBlock title="对应素材" items={assetPaths} />}
      {artifactPaths.length > 0 && <SamplePathBlock title="将清理/重置对象" items={artifactPaths} />}
    </details>
  );
}

function SamplePathBlock({ title, items }: { title: string; items: string[] }) {
  return (
    <div className="plan-sample-block">
      <span>{title}</span>
      <ul>
        {items.slice(0, 5).map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  );
}
