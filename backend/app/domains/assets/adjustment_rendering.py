from __future__ import annotations

import hashlib
import io
import json
import time
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps

from backend.app.domains.assets.adjustment_model import (
    DEFAULT_TEMPERATURE_KELVIN,
    clamp_float,
    default_adjustments,
    normalize_adjustments,
    normalize_baseline,
)
from backend.app.domains.assets.adjustment_rendering_math import (
    MAX_16BIT,
    apply_channel_curves_16,
    apply_luma_user_curve,
    apply_luminance_curve_16,
    apply_saturation_16,
    apply_scene_linear_contrast,
    apply_user_curves_16,
    curve_lut_16,
    fit_channel_distribution_curves_16,
    fit_distribution_curve_16,
    float_array_to_uint16,
    linear16_to_srgb16,
    luma16_from_array,
    luma16_from_values,
    pchip_lut_16,
    saturation_factor_from_slider,
    srgb16_to_linear16,
    to_uint8,
    white_balance_rgb_gains,
)
from backend.app.domains.thumbnails.derivatives import (
    RAW_MATCH_CHANNEL_BLEND,
    apply_saturation_factor,
    crop_low_signal_borders,
    distribution_pixels,
    embedded_raw_full_preview_image,
    fit_saturation_factor,
    image_without_orientation_metadata,
)
from backend.app.image_support import open_pillow_image
from backend.app.media_types import RAW_EXTENSIONS

HISTOGRAM_BINS = 256
CAMERA_MATCH_PRESET_VERSION = "camera_distribution_match_v2"
CAMERA_MATCH_PRESET_CACHE_LIMIT = 24
RAW_NEUTRAL_CACHE_VERSION = "raw_neutral_full_amaze_v1"
RAW_NEUTRAL_CACHE_LIMIT = 1


@dataclass(frozen=True)
class CameraDistributionMatchPreset:
    crop_box: tuple[int, int, int, int]
    luma_curve: np.ndarray
    channel_curves: np.ndarray
    saturation_factor: float


@dataclass(frozen=True)
class RawNeutralPreview:
    crop_box: tuple[int, int, int, int]
    array16: np.ndarray


_camera_match_preset_cache: OrderedDict[str, CameraDistributionMatchPreset] = OrderedDict()
_raw_neutral_cache: OrderedDict[str, RawNeutralPreview] = OrderedDict()

def adjusted_preview_image(
    file_path: Path,
    file_format: str,
    adjustments: dict[str, Any],
    baseline: dict[str, Any] | None = None,
    *,
    diagnostics: dict[str, Any] | None = None,
) -> Image.Image:
    suffix = f".{(file_format or file_path.suffix.lstrip('.')).lower()}"
    if suffix in RAW_EXTENSIONS:
        return adjusted_raw_preview_image(file_path, adjustments, baseline, diagnostics=diagnostics)
    return adjusted_pillow_preview_image(file_path, adjustments, baseline, diagnostics=diagnostics)


def adjusted_raw_preview_image(
    file_path: Path,
    adjustments: dict[str, Any],
    baseline: dict[str, Any] | None = None,
    *,
    diagnostics: dict[str, Any] | None = None,
) -> Image.Image:
    import rawpy

    baseline = normalize_baseline(baseline)
    adjustments = normalize_adjustments(adjustments, baseline)
    with rawpy.imread(str(file_path)) as raw:
        with timed_stage(diagnostics, "camera_preset_ms"):
            preset = get_camera_distribution_match_preset(file_path, raw, rawpy, baseline, diagnostics=diagnostics)
        with timed_stage(diagnostics, "raw_decode_ms"):
            neutral_preview = get_raw_neutral_preview(file_path, raw, adjustments, baseline, preset.crop_box if preset is not None else None, diagnostics=diagnostics)
        neutral = neutral_preview.array16.astype(np.float32, copy=True)
        if preset is not None:
            diagnostics_set(diagnostics, "raw_crop_source", "preset")
        else:
            diagnostics_set(diagnostics, "raw_crop_source", "decode")
        with timed_stage(diagnostics, "pre_adjust_ms"):
            working = apply_pre_match_adjustments(neutral, adjustments, apply_white_balance=False)
        if preset is not None:
            with timed_stage(diagnostics, "camera_preset_apply_ms"):
                working = apply_camera_distribution_match_with_preset(working, preset)
        with timed_stage(diagnostics, "post_adjust_ms"):
            working = apply_post_match_adjustments(working, adjustments)
        with timed_stage(diagnostics, "to_uint8_ms"):
            return Image.fromarray(to_uint8(working), "RGB")


def raw_postprocess_array16(raw: Any, *, half_size: bool, user_wb: list[float] | None = None) -> np.ndarray:
    try:
        import rawpy as rawpy_module
    except Exception:
        rawpy_module = None
    kwargs: dict[str, Any] = {
        "half_size": half_size,
        "no_auto_bright": True,
        "output_bps": 16,
        "gamma": (1, 1),
    }
    kwargs.update(high_quality_raw_postprocess_kwargs(rawpy_module, half_size=half_size))
    if user_wb:
        kwargs["use_camera_wb"] = False
        kwargs["user_wb"] = user_wb
    else:
        kwargs["use_camera_wb"] = True
    rgb = raw.postprocess(
        **kwargs,
    )
    if isinstance(rgb, Image.Image):
        arr = np.asarray(rgb.convert("RGB"), dtype=np.float32)
        return arr * 257.0 if arr.max(initial=0) <= 255 else arr
    return np.asarray(rgb, dtype=np.float32)


def high_quality_raw_postprocess_kwargs(rawpy_module: Any | None, *, half_size: bool) -> dict[str, Any]:
    if half_size or rawpy_module is None:
        return {}
    kwargs: dict[str, Any] = {"median_filter_passes": 1}
    demosaic = getattr(rawpy_module, "DemosaicAlgorithm", None)
    amaze = getattr(demosaic, "AMAZE", None) if demosaic is not None else None
    # rawpy 用 isSupported=False 标记当前 LibRaw 不含的算法，继续传入会抛 NotSupportedError；None 表示未知，保留原行为。
    if amaze is not None and getattr(amaze, "isSupported", None) is not False:
        kwargs["demosaic_algorithm"] = amaze
    fbdd_modes = getattr(rawpy_module, "FBDDNoiseReductionMode", None)
    fbdd_light = getattr(fbdd_modes, "Light", None) if fbdd_modes is not None else None
    if fbdd_light is not None:
        kwargs["fbdd_noise_reduction"] = fbdd_light
    return kwargs

def raw_user_white_balance(raw: Any, adjustments: dict[str, Any], baseline: dict[str, Any]) -> list[float] | None:
    camera_wb = list(getattr(raw, "camera_whitebalance", []) or [])
    if len(camera_wb) < 3 or not any(float(value or 0) > 0 for value in camera_wb[:3]):
        return None
    base_temperature = float(baseline.get("temperature_kelvin") or DEFAULT_TEMPERATURE_KELVIN)
    target_temperature = float(adjustments["temperature_kelvin"])
    target_tint = float(adjustments["tint"])
    base_tint = float(baseline.get("tint") or 0.0)
    ratio = white_balance_rgb_gains(target_temperature, target_tint) / white_balance_rgb_gains(base_temperature, base_tint)
    red = max(0.05, float(camera_wb[0]) * float(ratio[0]))
    green_1 = max(0.05, float(camera_wb[1]) * float(ratio[1]))
    blue = max(0.05, float(camera_wb[2]) * float(ratio[2]))
    # rawpy 的第 4 个乘数为 0 表示“与第一个绿通道相同”（富士 RAF 等常见）；夹到 0.05 会让 LibRaw 按它归一化，整张图溢出成全白。
    has_second_green = len(camera_wb) > 3 and float(camera_wb[3] or 0) > 0
    green_2 = max(0.05, float(camera_wb[3]) * float(ratio[1])) if has_second_green else green_1
    return [red, green_1, blue, green_2]


def estimate_temperature_from_camera_wb(camera_wb: list[Any]) -> float:
    red = max(0.01, float(camera_wb[0] or 1.0))
    blue = max(0.01, float(camera_wb[2] or 1.0))
    # This is an approximation for UI initialization; the authoritative color correction uses multipliers.
    return clamp_float(DEFAULT_TEMPERATURE_KELVIN * np.sqrt(red / blue), 2000.0, 50000.0)


def estimate_tint_from_camera_wb(camera_wb: list[Any]) -> float:
    # rawpy exposes camera WB as authoritative channel multipliers, not as a Lightroom-style
    # green/magenta tint value. Keep the UI baseline centered; tint remains a user offset.
    return 0.0


def crop_array_to_box(arr: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
    left, top, right, bottom = box
    return arr[top:bottom, left:right].copy()


def adjusted_pillow_preview_image(
    file_path: Path,
    adjustments: dict[str, Any],
    baseline: dict[str, Any] | None = None,
    *,
    diagnostics: dict[str, Any] | None = None,
) -> Image.Image:
    baseline = normalize_baseline(baseline)
    adjustments = normalize_adjustments(adjustments, baseline)
    with timed_stage(diagnostics, "pillow_open_ms"):
        with open_pillow_image(file_path) as image:
            oriented = ImageOps.exif_transpose(image).convert("RGB")
            arr = srgb16_to_linear16(np.asarray(oriented, dtype=np.float32) * 257.0)
    with timed_stage(diagnostics, "pre_adjust_ms"):
        arr = apply_pre_match_adjustments(arr, adjustments, apply_white_balance=True)
    with timed_stage(diagnostics, "post_adjust_ms"):
        arr = apply_post_match_adjustments(arr, adjustments)
    with timed_stage(diagnostics, "to_uint8_ms"):
        return Image.fromarray(to_uint8(linear16_to_srgb16(arr)), "RGB")


def apply_pre_match_adjustments(arr: np.ndarray, adjustments: dict[str, Any], *, apply_white_balance: bool = True) -> np.ndarray:
    adjustments = normalize_adjustments(adjustments)
    working = arr.astype(np.float32, copy=True)
    if apply_white_balance:
        gains = white_balance_rgb_gains(float(adjustments["temperature_kelvin"]), float(adjustments["tint"]))
        working *= gains.reshape(1, 1, 3)
    working *= float(2.0 ** float(adjustments["exposure_ev"]))
    working = apply_scene_linear_contrast(working, float(adjustments["contrast"]))
    return np.clip(working, 0, MAX_16BIT)


def get_camera_distribution_match_preset(
    file_path: Path,
    raw: Any,
    rawpy_module: Any,
    baseline: dict[str, Any],
    *,
    diagnostics: dict[str, Any] | None = None,
) -> CameraDistributionMatchPreset | None:
    key = camera_distribution_match_cache_key(file_path, baseline)
    cached = _camera_match_preset_cache.get(key)
    if cached is not None:
        _camera_match_preset_cache.move_to_end(key)
        diagnostics_set(diagnostics, "camera_preset_cache", "hit")
        return cached

    target = embedded_raw_full_preview_image(raw, formats=getattr(rawpy_module, "ThumbFormat", None))
    if target is None:
        diagnostics_set(diagnostics, "camera_preset_cache", "missing_target")
        return None

    diagnostics_set(diagnostics, "camera_preset_cache", "miss")
    baseline_adjustments = default_adjustments(baseline)
    baseline_user_wb = raw_user_white_balance(raw, baseline_adjustments, baseline)
    with timed_stage(diagnostics, "camera_preset_decode_ms"):
        baseline_full = raw_postprocess_array16(
            raw,
            half_size=False,
            user_wb=baseline_user_wb,
        )
    _cropped, crop_box = crop_low_signal_borders(Image.fromarray(to_uint8(baseline_full), "RGB"))
    baseline_neutral = crop_array_to_box(baseline_full, crop_box)
    remember_raw_neutral_preview(raw_neutral_cache_key(file_path, baseline_user_wb), RawNeutralPreview(crop_box, float_array_to_uint16(baseline_neutral)))
    preset = fit_camera_distribution_match_preset(
        baseline_neutral,
        image_without_orientation_metadata(target.convert("RGB")),
        crop_box,
    )
    remember_camera_distribution_match_preset(key, preset)
    return preset


def camera_distribution_match_cache_key(file_path: Path, baseline: dict[str, Any]) -> str:
    try:
        stat = file_path.stat()
        file_identity = f"{file_path.resolve()}:{stat.st_size}:{stat.st_mtime_ns}"
    except OSError:
        file_identity = str(file_path.resolve())
    baseline_identity = json.dumps(
        {
            "temperature_kelvin": round(float(baseline.get("temperature_kelvin") or DEFAULT_TEMPERATURE_KELVIN), 2),
            "tint": round(float(baseline.get("tint") or 0.0), 3),
            "working_domain": baseline.get("working_domain") or "scene-linear",
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(f"{CAMERA_MATCH_PRESET_VERSION}:{file_identity}:{baseline_identity}".encode("utf-8")).hexdigest()


def remember_camera_distribution_match_preset(key: str, preset: CameraDistributionMatchPreset) -> None:
    _camera_match_preset_cache[key] = preset
    _camera_match_preset_cache.move_to_end(key)
    while len(_camera_match_preset_cache) > CAMERA_MATCH_PRESET_CACHE_LIMIT:
        _camera_match_preset_cache.popitem(last=False)


def get_raw_neutral_preview(
    file_path: Path,
    raw: Any,
    adjustments: dict[str, Any],
    baseline: dict[str, Any],
    crop_box: tuple[int, int, int, int] | None = None,
    *,
    diagnostics: dict[str, Any] | None = None,
) -> RawNeutralPreview:
    user_wb = raw_user_white_balance(raw, adjustments, baseline)
    key = raw_neutral_cache_key(file_path, user_wb)
    cached = _raw_neutral_cache.get(key)
    if cached is not None:
        _raw_neutral_cache.move_to_end(key)
        diagnostics_set(diagnostics, "raw_decode_cache", "hit")
        return RawNeutralPreview(cached.crop_box, cached.array16)

    diagnostics_set(diagnostics, "raw_decode_cache", "miss")
    decoded = raw_postprocess_array16(raw, half_size=False, user_wb=user_wb)
    if crop_box is None:
        _cropped, crop_box = crop_low_signal_borders(Image.fromarray(to_uint8(decoded), "RGB"))
    cropped = crop_array_to_box(decoded, crop_box)
    preview = RawNeutralPreview(crop_box, float_array_to_uint16(cropped))
    remember_raw_neutral_preview(key, preview)
    return preview


def raw_neutral_cache_key(file_path: Path, user_wb: list[float] | None) -> str:
    try:
        stat = file_path.stat()
        file_identity = f"{file_path.resolve()}:{stat.st_size}:{stat.st_mtime_ns}"
    except OSError:
        file_identity = str(file_path.resolve())
    wb_identity = "camera" if user_wb is None else ",".join(f"{float(value):.6f}" for value in user_wb)
    return hashlib.sha256(f"{RAW_NEUTRAL_CACHE_VERSION}:{file_identity}:{wb_identity}".encode("utf-8")).hexdigest()


def remember_raw_neutral_preview(key: str, preview: RawNeutralPreview) -> None:
    _raw_neutral_cache[key] = preview
    _raw_neutral_cache.move_to_end(key)
    while len(_raw_neutral_cache) > RAW_NEUTRAL_CACHE_LIMIT:
        _raw_neutral_cache.popitem(last=False)


def fit_camera_distribution_match_preset(neutral: np.ndarray, target: Image.Image, crop_box: tuple[int, int, int, int] | None = None) -> CameraDistributionMatchPreset:
    if crop_box is None:
        crop_box = (0, 0, int(neutral.shape[1]), int(neutral.shape[0]))
    source_samples = distribution_pixels(Image.fromarray(to_uint8(neutral), "RGB")).astype(np.float32) * 257.0
    target_samples = distribution_pixels(target).astype(np.float32) * 257.0
    if len(source_samples) < 64 or len(target_samples) < 64:
        identity = np.arange(65536, dtype=np.float32)
        return CameraDistributionMatchPreset(crop_box, identity, np.stack([identity, identity, identity]), 1.0)
    luma_curve = fit_distribution_curve_16(luma16_from_values(source_samples), luma16_from_values(target_samples))
    matched_samples = distribution_pixels(Image.fromarray(to_uint8(apply_luminance_curve_16(neutral, luma_curve)), "RGB")).astype(np.float32) * 257.0
    channel_curves = fit_channel_distribution_curves_16(matched_samples, target_samples)
    saturation_factor = fit_saturation_factor(matched_samples / 257.0, target_samples / 257.0)
    return CameraDistributionMatchPreset(crop_box, luma_curve, channel_curves, float(saturation_factor))


def apply_camera_distribution_match_with_preset(working: np.ndarray, preset: CameraDistributionMatchPreset) -> np.ndarray:
    matched = apply_luminance_curve_16(working, preset.luma_curve)
    channel_matched = apply_channel_curves_16(matched, preset.channel_curves)
    output = (matched * (1.0 - RAW_MATCH_CHANNEL_BLEND)) + (channel_matched * RAW_MATCH_CHANNEL_BLEND)
    return np.clip(apply_saturation_factor(output / 257.0, preset.saturation_factor) * 257.0, 0, MAX_16BIT)


def apply_camera_distribution_match(working: np.ndarray, neutral: np.ndarray, target: Image.Image) -> np.ndarray:
    preset = fit_camera_distribution_match_preset(neutral, target)
    return apply_camera_distribution_match_with_preset(working, preset)


def apply_post_match_adjustments(arr: np.ndarray, adjustments: dict[str, Any]) -> np.ndarray:
    adjustments = normalize_adjustments(adjustments)
    saturation = saturation_factor_from_slider(float(adjustments["saturation"]))
    working = apply_saturation_16(arr, saturation)
    working = apply_user_curves_16(working, adjustments["curves"])
    return np.clip(working, 0, MAX_16BIT)


def rgb_histogram(image: Image.Image, bins: int = HISTOGRAM_BINS) -> dict[str, Any]:
    rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    channels: dict[str, list[int]] = {}
    for index, name in enumerate(("r", "g", "b")):
        counts = np.bincount(rgb[..., index].ravel(), minlength=bins)[:bins]
        channels[name] = [int(value) for value in counts]
    return {
        "bins": bins,
        "r": channels["r"],
        "g": channels["g"],
        "b": channels["b"],
        "max_count": max([0, *channels["r"], *channels["g"], *channels["b"]]),
    }


def render_timing_diagnostics() -> dict[str, Any]:
    return {
        "raw_decode_cache": "n/a",
        "camera_preset_cache": "n/a",
    }


@contextmanager
def timed_stage(diagnostics: dict[str, Any] | None, key: str):
    if diagnostics is None:
        yield
        return
    started = time.perf_counter()
    try:
        yield
    finally:
        diagnostics[key] = round(float(diagnostics.get(key, 0.0)) + elapsed_ms(started), 2)


def elapsed_ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000.0


def diagnostics_set(diagnostics: dict[str, Any] | None, key: str, value: Any) -> None:
    if diagnostics is not None:
        diagnostics[key] = value


def jpeg_bytes(image: Image.Image) -> bytes:
    output = io.BytesIO()
    image.convert("RGB").save(output, format="JPEG", quality=96, optimize=True, subsampling=0)
    return output.getvalue()
