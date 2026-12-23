import { ChevronsUpDown, Image as ImageIcon, ListFilter, Play, Sparkles, Trash2 } from "lucide-react";
import { PanelHeader } from "./PanelHeader";

export type VideoStageName = "proxy" | "shot-detect" | "keyframes" | "embeddings" | "cleanup-proxies";

export type VideoShotSettings = {
  shot_detector: "content" | "openclip_kts" | "scenedetect" | "transnetv2";
  sample_interval_seconds: number;
  min_segment_seconds: number;
  target_segment_seconds: number;
  max_segment_seconds: number;
  keyframes_per_segment: number;
};

export function VideoShotSettingsPanel({
  value,
  onChange,
}: {
  value: VideoShotSettings;
  onChange: (next: VideoShotSettings) => void;
}) {
  function update<K extends keyof VideoShotSettings>(key: K, nextValue: VideoShotSettings[K]) {
    onChange({ ...value, [key]: nextValue });
  }

  return (
    <section className="panel video-shot-settings">
      <PanelHeader icon={<ListFilter size={15} />} title="兴趣点切分参数" />
      <label>
        <span>采样间隔（秒）</span>
        <input
          type="number"
          min="0.25"
          max="10"
          step="0.25"
          value={value.sample_interval_seconds}
          onChange={(event) => update("sample_interval_seconds", Math.max(0.25, Number(event.target.value) || 1))}
        />
      </label>
      <label>
        <span>最短段（秒）</span>
        <input
          type="number"
          min="1"
          max="600"
          step="1"
          value={value.min_segment_seconds}
          onChange={(event) => update("min_segment_seconds", Math.max(1, Math.round(Number(event.target.value) || 30)))}
        />
      </label>
      <label>
        <span>目标段（秒）</span>
        <input
          type="number"
          min="1"
          max="900"
          step="1"
          value={value.target_segment_seconds}
          onChange={(event) => update("target_segment_seconds", Math.max(1, Math.round(Number(event.target.value) || 60)))}
        />
      </label>
      <label>
        <span>最长段（秒）</span>
        <input
          type="number"
          min="1"
          max="1800"
          step="1"
          value={value.max_segment_seconds}
          onChange={(event) => update("max_segment_seconds", Math.max(1, Math.round(Number(event.target.value) || 90)))}
        />
      </label>
      <label>
        <span>每段关键帧</span>
        <input
          type="number"
          min="1"
          max="3"
          step="1"
          value={value.keyframes_per_segment}
          onChange={(event) => update("keyframes_per_segment", Math.max(1, Math.min(3, Math.round(Number(event.target.value) || 1))))}
        />
      </label>
      <button
        type="button"
        onClick={() =>
          onChange({
            shot_detector: "content",
            sample_interval_seconds: 1,
            min_segment_seconds: 30,
            target_segment_seconds: 60,
            max_segment_seconds: 90,
            keyframes_per_segment: 1,
          })
        }
      >
        恢复默认
      </button>
    </section>
  );
}

export function VideoStageButtons({
  onRun,
  onRunAll,
  compact = false,
  disabled = false,
}: {
  onRun: (stage: VideoStageName) => void;
  onRunAll: () => void;
  compact?: boolean;
  disabled?: boolean;
}) {
  return (
    <div className={compact ? "video-stage-row compact" : "video-stage-row"}>
      <span>视频测试流程</span>
      <button title="建代理" disabled={disabled} onClick={() => onRun("proxy")}><Play size={14} /></button>
      <button title="兴趣点切分" disabled={disabled} onClick={() => onRun("shot-detect")}><ListFilter size={14} /></button>
      <button title="提取静帧" disabled={disabled} onClick={() => onRun("keyframes")}><ImageIcon size={14} /></button>
      <button title="生成视频向量" disabled={disabled} onClick={() => onRun("embeddings")}><Sparkles size={14} /></button>
      <button title="删除临时代理" disabled={disabled} onClick={() => onRun("cleanup-proxies")}><Trash2 size={14} /></button>
      <button title="全流程" disabled={disabled} onClick={onRunAll}><ChevronsUpDown size={14} /></button>
    </div>
  );
}
