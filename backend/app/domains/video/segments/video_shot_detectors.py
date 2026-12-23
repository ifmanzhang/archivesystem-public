from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from backend.app.domains.video.video_models import ShotRange, VideoMetadata


def make_shot_detector(
    settings: Any,
    *,
    detector_name: str | None = None,
    cut_threshold: float | None = None,
    gradual_threshold: float | None = None,
    min_shot_frames: int | None = None,
    merge_gap_frames: int | None = None,
):
    detector = (detector_name or settings.shot_detector or "transnetv2").lower()
    if detector in {"openclip_kts", "interest", "interest_kts", "content", "runner", "ffmpeg_content"}:
        return None
    if detector == "transnetv2":
        return TransNetV2ShotDetector(
            model_dir=settings.transnetv2_model_dir,
            cut_threshold=settings.transnetv2_cut_threshold if cut_threshold is None else cut_threshold,
            gradual_threshold=settings.transnetv2_gradual_threshold if gradual_threshold is None else gradual_threshold,
            min_shot_frames=settings.transnetv2_min_shot_frames if min_shot_frames is None else min_shot_frames,
            merge_gap_frames=settings.transnetv2_merge_gap_frames if merge_gap_frames is None else merge_gap_frames,
        )
    if detector in {"scenedetect", "pyscenedetect"}:
        return PySceneDetectShotDetector()
    raise ValueError(f"unsupported shot detector: {detector}")


class PySceneDetectShotDetector:
    name = "scenedetect"

    def detect(self, source: Path, metadata: VideoMetadata) -> list[ShotRange]:
        try:
            from scenedetect import ContentDetector, SceneManager, open_video
        except Exception as exc:
            raise RuntimeError("PySceneDetect is not installed. Run setup.ps1 or install scenedetect[opencv].") from exc
        video = open_video(str(source))
        scene_manager = SceneManager()
        scene_manager.add_detector(ContentDetector())
        scene_manager.detect_scenes(video=video)
        scene_list = scene_manager.get_scene_list()
        shots: list[ShotRange] = []
        for index, (start, end) in enumerate(scene_list):
            shots.append(ShotRange(index, int(start.get_seconds() * 1000), int(end.get_seconds() * 1000)))
        if not shots:
            duration = max(1, int((metadata.duration or 1.0) * 1000))
            shots.append(ShotRange(0, 0, duration))
        return shots


class TransNetV2ShotDetector:
    name = "transnetv2"

    def __init__(
        self,
        *,
        model_dir: Path | None,
        cut_threshold: float = 0.5,
        gradual_threshold: float = 0.5,
        min_shot_frames: int = 12,
        merge_gap_frames: int = 6,
        device: str = "auto",
    ):
        self.model_dir = model_dir
        self.cut_threshold = cut_threshold
        self.gradual_threshold = gradual_threshold
        self.min_shot_frames = min_shot_frames
        self.merge_gap_frames = merge_gap_frames
        self.device = device
        self._model = None

    def detect(self, source: Path, metadata: VideoMetadata) -> list[ShotRange]:
        model = self._load_model()
        fps = float(metadata.fps or 25.0)
        if hasattr(model, "predict_video"):
            _frames, single_frame_pred, all_frame_pred = model.predict_video(str(source))
            shots = self._shots_from_predictions(_tensor_to_list(single_frame_pred), fps, self.cut_threshold)
            gradual_shots = self._shots_from_predictions(_tensor_to_list(all_frame_pred), fps, self.gradual_threshold)
            shots.extend(gradual_shots)
        elif hasattr(model, "predict_video_with_scenes"):
            results = model.predict_video_with_scenes(str(source), threshold=self.cut_threshold)
            shots = self._shots_from_scene_dicts(results.get("scenes", []) if isinstance(results, dict) else [], fps)
        elif hasattr(model, "detect_scenes"):
            results = model.detect_scenes(str(source), threshold=self.cut_threshold)
            shots = self._shots_from_generic_scenes(results.get("scenes", []) if isinstance(results, dict) else results, fps)
        else:
            raise RuntimeError("TransNetV2 model does not expose a supported inference method")
        shots = _normalize_shots(shots, metadata, self.min_shot_frames, self.merge_gap_frames, fps)
        if not shots:
            # 一镜到底的素材检测不到切点：与 PySceneDetect 一致，整条当作一个镜头。
            duration_ms = int((metadata.duration or 0) * 1000)
            if duration_ms <= 0:
                raise RuntimeError("TransNetV2 returned no shot ranges")
            shots = [ShotRange(0, 0, duration_ms)]
        return shots

    def _load_model(self):
        if self._model is not None:
            return self._model
        try:
            import torch
            from transnetv2_pytorch import TransNetV2
        except Exception as exc:
            raise RuntimeError(
                "TransNetV2 PyTorch is not installed. Run scripts/windows/setup.ps1 to install transnetv2-pytorch."
            ) from exc
        weight_path = _find_transnetv2_weight(self.model_dir)
        device = _torch_device(torch, self.device)
        try:
            model = TransNetV2(device=device)
        except TypeError:
            model = TransNetV2()
        if weight_path:
            state_dict = torch.load(str(weight_path), map_location=device)
            model.load_state_dict(state_dict)
        elif self.model_dir and self.model_dir.exists():
            raise RuntimeError(f"TransNetV2 weight file not found under {self.model_dir}")
        if hasattr(model, "to"):
            model.to(device)
        if hasattr(model, "eval"):
            model.eval()
        self._model = model
        return model

    def _shots_from_scene_dicts(self, scenes: list[Any], fps: float) -> list[ShotRange]:
        shots: list[ShotRange] = []
        for index, scene in enumerate(scenes):
            if not isinstance(scene, dict):
                continue
            start_ms = _scene_value_ms(scene, "start_time", "start_frame", fps)
            end_ms = _scene_value_ms(scene, "end_time", "end_frame", fps)
            if end_ms > start_ms:
                shots.append(ShotRange(index, start_ms, end_ms))
        return shots

    def _shots_from_generic_scenes(self, scenes: Any, fps: float) -> list[ShotRange]:
        shots: list[ShotRange] = []
        for index, scene in enumerate(scenes or []):
            if isinstance(scene, dict):
                start_ms = _scene_value_ms(scene, "start_time", "start_frame", fps)
                end_ms = _scene_value_ms(scene, "end_time", "end_frame", fps)
            elif isinstance(scene, (list, tuple)) and len(scene) >= 2:
                start_ms = int(float(scene[0]) * 1000 / fps)
                end_ms = int(float(scene[1]) * 1000 / fps)
            else:
                continue
            if end_ms > start_ms:
                shots.append(ShotRange(index, start_ms, end_ms))
        return shots

    def _shots_from_predictions(self, predictions: list[float], fps: float, threshold: float) -> list[ShotRange]:
        cut_frames = [index for index, score in enumerate(predictions) if float(score) >= threshold]
        if not cut_frames:
            return []
        ranges: list[tuple[int, int]] = []
        start = 0
        for frame in cut_frames:
            if frame - start >= self.min_shot_frames:
                ranges.append((start, frame))
                start = frame + 1
        if start < len(predictions):
            ranges.append((start, len(predictions) - 1))
        return [ShotRange(index, int(s * 1000 / fps), int(e * 1000 / fps)) for index, (s, e) in enumerate(ranges) if e > s]


def _find_transnetv2_weight(model_dir: Path | None) -> Path | None:
    if not model_dir or not model_dir.exists():
        return None
    candidates = [
        path
        for path in model_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in {".pt", ".pth", ".ckpt"}
    ]
    if not candidates:
        return None
    candidates.sort(key=lambda path: (0 if "transnet" in path.name.lower() else 1, len(path.parts), path.name.lower()))
    return candidates[0]


def _torch_device(torch_module: Any, requested: str) -> str:
    requested = (requested or "auto").lower()
    if requested == "cuda":
        return "cuda" if torch_module.cuda.is_available() else "cpu"
    if requested == "cpu":
        return "cpu"
    return "cuda" if torch_module.cuda.is_available() else "cpu"


def _tensor_to_list(value: Any) -> list[float]:
    if hasattr(value, "detach"):
        value = value.detach()
    if hasattr(value, "cpu"):
        value = value.cpu()
    if hasattr(value, "numpy"):
        value = value.numpy()
    if hasattr(value, "tolist"):
        value = value.tolist()
    output: list[float] = []

    def visit(item: Any) -> None:
        if isinstance(item, (list, tuple)):
            for child in item:
                visit(child)
        else:
            try:
                output.append(float(item))
            except Exception:
                pass

    visit(value)
    return output


def _scene_value_ms(scene: dict[str, Any], time_key: str, frame_key: str, fps: float) -> int:
    if time_key in scene and scene[time_key] not in (None, ""):
        value = scene[time_key]
        if hasattr(value, "get_seconds"):
            return int(value.get_seconds() * 1000)
        text = str(value)
        try:
            return int(float(text) * 1000)
        except ValueError:
            match = re.match(r"(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)$", text)
            if match:
                hours = float(match.group(1) or 0)
                minutes = float(match.group(2))
                seconds = float(match.group(3))
                return int(((hours * 3600) + (minutes * 60) + seconds) * 1000)
    frame = scene.get(frame_key)
    if frame not in (None, ""):
        try:
            return int(float(frame) * 1000 / max(fps, 0.001))
        except Exception:
            return 0
    return 0


def _normalize_shots(
    shots: list[ShotRange],
    metadata: VideoMetadata,
    min_shot_frames: int,
    merge_gap_frames: int,
    fps: float,
) -> list[ShotRange]:
    duration_ms = int((metadata.duration or 0) * 1000)
    min_ms = int(min_shot_frames * 1000 / max(fps, 0.001))
    merge_gap_ms = int(merge_gap_frames * 1000 / max(fps, 0.001))
    normalized: list[ShotRange] = []
    for shot in sorted(shots, key=lambda item: (item.start_ms, item.end_ms)):
        start_ms = max(0, int(shot.start_ms))
        end_ms = max(start_ms + 1, int(shot.end_ms))
        if duration_ms:
            end_ms = min(end_ms, duration_ms)
        if end_ms - start_ms < min_ms:
            continue
        if normalized and start_ms - normalized[-1].end_ms <= merge_gap_ms:
            previous = normalized[-1]
            normalized[-1] = ShotRange(previous.shot_index, previous.start_ms, max(previous.end_ms, end_ms))
        else:
            normalized.append(ShotRange(len(normalized), start_ms, end_ms))
    return [ShotRange(index, shot.start_ms, shot.end_ms) for index, shot in enumerate(normalized)]
