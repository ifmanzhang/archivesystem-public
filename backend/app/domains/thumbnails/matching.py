from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageFilter


RAW_MATCH_FIT_EDGE = 768
RAW_MATCH_CURVE_QUANTILES = np.array(
    [
        0.02,
        0.05,
        0.1,
        0.25,
        0.5,
        1,
        2,
        5,
        10,
        18,
        28,
        40,
        50,
        60,
        72,
        82,
        90,
        95,
        98,
        99,
        99.5,
        99.75,
        99.9,
        99.95,
        99.98,
    ],
    dtype=np.float32,
)
RAW_MATCH_CHANNEL_BLEND = 0.28
RAW_MATCH_LUMA_RATIO_MIN = 0.06
RAW_MATCH_LUMA_RATIO_MAX = 10.0


def match_raw_preview_to_camera_jpeg(
    source: Image.Image,
    target: Image.Image,
    *,
    debug_dir: Path | None = None,
) -> Image.Image:
    source_rgb = source.convert("RGB")
    target_rgb = target.convert("RGB")
    cropped_source, crop_box = crop_low_signal_borders(source_rgb)
    denoised_source = denoise_match_source(cropped_source)
    source_fit = resize_for_distribution_fit(denoised_source, RAW_MATCH_FIT_EDGE)
    target_fit = resize_for_distribution_fit(target_rgb, RAW_MATCH_FIT_EDGE)
    source_samples = distribution_pixels(source_fit)
    target_samples = distribution_pixels(target_fit)
    if len(source_samples) < 64 or len(target_samples) < 64:
        return target_rgb.copy()

    source_luma = luma_from_values(source_samples)
    target_luma = luma_from_values(target_samples)
    luma_curve = fit_distribution_curve(source_luma, target_luma)
    source_fit_luma = apply_luminance_curve(np.asarray(source_fit, dtype=np.float32), luma_curve)
    source_channel_samples = distribution_pixels(Image.fromarray(source_fit_luma.astype(np.uint8), "RGB"))
    channel_curves = fit_channel_distribution_curves(source_channel_samples, target_samples)
    saturation_factor = fit_saturation_factor(source_channel_samples, target_samples)

    output_size = matched_preview_output_size(denoised_source.size, target_rgb.size)
    output_source = (
        denoised_source
        if output_size == denoised_source.size
        else denoised_source.resize(output_size, Image.Resampling.BICUBIC)
    )
    luma_matched = apply_luminance_curve(np.asarray(output_source, dtype=np.float32), luma_curve)
    channel_matched = apply_channel_curves(luma_matched, channel_curves).astype(np.float32)
    output = (luma_matched * (1.0 - RAW_MATCH_CHANNEL_BLEND)) + (channel_matched * RAW_MATCH_CHANNEL_BLEND)
    output = apply_saturation_factor(output, saturation_factor)
    output_image = Image.fromarray(np.clip(np.rint(output), 0, 255).astype(np.uint8), "RGB")
    save_raw_match_debug(
        debug_dir,
        source_rgb=source_rgb,
        cropped_source=cropped_source,
        denoised_source=denoised_source,
        target_rgb=target_rgb,
        source_fit=source_fit,
        target_fit=target_fit,
        luma_matched=Image.fromarray(np.clip(np.rint(luma_matched), 0, 255).astype(np.uint8), "RGB"),
        output_image=output_image,
        metadata={
            "source_size": source_rgb.size,
            "target_size": target_rgb.size,
            "crop_box": crop_box,
            "output_size": output_image.size,
            "saturation_factor": saturation_factor,
            "channel_blend": RAW_MATCH_CHANNEL_BLEND,
        },
    )
    return output_image


def matched_preview_output_size(source_size: tuple[int, int], target_size: tuple[int, int]) -> tuple[int, int]:
    source_pixels = max(1, source_size[0] * source_size[1])
    target_pixels = max(1, target_size[0] * target_size[1])
    return target_size if target_pixels <= source_pixels else source_size


def bounded_fit_size(source_size: tuple[int, int], target_size: tuple[int, int], max_edge: int) -> tuple[int, int]:
    width, height = target_size
    if width <= 0 or height <= 0:
        width, height = source_size
    scale = min(1.0, max_edge / max(width, height, 1))
    return max(1, int(round(width * scale))), max(1, int(round(height * scale)))


def crop_low_signal_borders(image: Image.Image) -> tuple[Image.Image, tuple[int, int, int, int]]:
    arr = np.asarray(image.convert("RGB"), dtype=np.float32)
    height, width = arr.shape[:2]
    if width < 16 or height < 16:
        return image, (0, 0, width, height)
    luma = luma_from_array(arr)
    row_mean = luma.mean(axis=1)
    row_std = luma.std(axis=1)
    col_mean = luma.mean(axis=0)
    col_std = luma.std(axis=0)
    max_y_crop = max(1, int(height * 0.12))
    max_x_crop = max(1, int(width * 0.12))

    def flat_border(mean: float, std: float) -> bool:
        return std < 1.5 and (mean < 8.0 or mean > 247.0)

    top = 0
    while top < max_y_crop and flat_border(float(row_mean[top]), float(row_std[top])):
        top += 1
    bottom = height
    while height - bottom < max_y_crop and bottom > top + 8 and flat_border(float(row_mean[bottom - 1]), float(row_std[bottom - 1])):
        bottom -= 1
    left = 0
    while left < max_x_crop and flat_border(float(col_mean[left]), float(col_std[left])):
        left += 1
    right = width
    while width - right < max_x_crop and right > left + 8 and flat_border(float(col_mean[right - 1]), float(col_std[right - 1])):
        right -= 1
    if left == 0 and top == 0 and right == width and bottom == height:
        return image, (0, 0, width, height)
    if (right - left) < width * 0.7 or (bottom - top) < height * 0.7:
        return image, (0, 0, width, height)
    return image.crop((left, top, right, bottom)), (left, top, right, bottom)


def denoise_match_source(image: Image.Image) -> Image.Image:
    if image.width < 4 or image.height < 4:
        return image
    filtered = image.filter(ImageFilter.MedianFilter(size=3))
    return Image.blend(image, filtered, 0.35)


def resize_for_distribution_fit(image: Image.Image, max_edge: int) -> Image.Image:
    scale = min(1.0, max_edge / max(image.width, image.height, 1))
    if scale >= 1.0:
        return image
    size = max(1, int(round(image.width * scale))), max(1, int(round(image.height * scale)))
    return image.resize(size, Image.Resampling.BICUBIC)


def distribution_pixels(image: Image.Image, *, max_samples: int = 60000, include_tails: bool = True) -> np.ndarray:
    arr = np.asarray(image.convert("RGB"), dtype=np.float32).reshape(-1, 3)
    finite = np.isfinite(arr).all(axis=1)
    arr = arr[finite]
    if not include_tails:
        luma = luma_from_values(arr)
        mask = (luma > 3.0) & (luma < 252.0) & (arr.min(axis=1) > 1.0) & (arr.max(axis=1) < 254.0)
        if mask.sum() < 64:
            mask = (luma > 1.0) & (luma < 254.0)
        if mask.sum() < 64:
            mask = np.ones(arr.shape[0], dtype=bool)
        arr = arr[mask]
    if len(arr) > max_samples:
        step = max(1, len(arr) // max_samples)
        arr = arr[::step][:max_samples]
    return arr


def luma_from_array(arr: np.ndarray) -> np.ndarray:
    return (arr[..., 0] * 0.2126) + (arr[..., 1] * 0.7152) + (arr[..., 2] * 0.0722)


def luma_from_values(values: np.ndarray) -> np.ndarray:
    return (values[:, 0] * 0.2126) + (values[:, 1] * 0.7152) + (values[:, 2] * 0.0722)


def fit_distribution_curve(source: np.ndarray, target: np.ndarray) -> np.ndarray:
    if len(source) < 64 or len(target) < 64:
        return np.arange(256, dtype=np.float32)
    source_values = np.clip(np.asarray(source, dtype=np.float32), 0, 255)
    target_values = np.clip(np.asarray(target, dtype=np.float32), 0, 255)
    source_points = np.percentile(source_values, RAW_MATCH_CURVE_QUANTILES)
    target_points = np.percentile(target_values, RAW_MATCH_CURVE_QUANTILES)
    source_black = float(np.percentile(source_values, 0.02))
    source_white = float(np.percentile(source_values, 99.98))
    target_black = float(np.percentile(target_values, 0.02))
    target_white = float(np.percentile(target_values, 99.98))
    curve_x = np.concatenate([[0.0, source_black], source_points, [source_white, 255.0]]).astype(np.float32)
    curve_y = np.concatenate([[target_black, target_black], target_points, [target_white, target_white]]).astype(np.float32)
    unique_x, unique_indices = np.unique(curve_x, return_index=True)
    unique_y = np.maximum.accumulate(curve_y[unique_indices])
    if len(unique_x) < 2:
        return np.arange(256, dtype=np.float32)
    curve = np.interp(np.arange(256, dtype=np.float32), unique_x, unique_y, left=unique_y[0], right=unique_y[-1])
    curve = smooth_curve(curve)
    curve[0] = target_black
    curve[-1] = target_white
    return np.maximum.accumulate(np.clip(curve, 0, 255)).astype(np.float32)


def smooth_curve(curve: np.ndarray) -> np.ndarray:
    kernel = np.array([1, 2, 3, 2, 1], dtype=np.float32)
    kernel /= kernel.sum()
    padded = np.pad(curve, (2, 2), mode="edge")
    return np.convolve(padded, kernel, mode="valid")


def apply_luminance_curve(source: np.ndarray, curve: np.ndarray) -> np.ndarray:
    luma = luma_from_array(source)
    mapped_luma = curve[np.clip(np.rint(luma), 0, 255).astype(np.uint8)]
    ratio = np.divide(mapped_luma + 1.0, luma + 1.0, out=np.ones_like(luma), where=(luma >= 0))
    ratio = np.clip(ratio, RAW_MATCH_LUMA_RATIO_MIN, RAW_MATCH_LUMA_RATIO_MAX)
    scaled = source * ratio[..., None]
    # Multiplication alone cannot lift pure black; this offset lets soft anchors affect clipped tails.
    scaled_luma = luma_from_array(scaled)
    luma_offset = mapped_luma - scaled_luma
    return np.clip(scaled + luma_offset[..., None], 0, 255)


def fit_channel_distribution_curves(mapped: np.ndarray, target: np.ndarray) -> np.ndarray:
    curves = np.zeros((3, 256), dtype=np.float32)
    for channel in range(3):
        if len(mapped) < 64 or len(target) < 64:
            curves[channel] = np.arange(256, dtype=np.float32)
            continue
        curves[channel] = fit_distribution_curve(mapped[:, channel], target[:, channel])
    return curves


def apply_channel_curves(source: np.ndarray, curves: np.ndarray) -> np.ndarray:
    clipped = np.clip(np.rint(source), 0, 255).astype(np.uint8)
    output = np.empty_like(clipped)
    for channel in range(3):
        output[..., channel] = np.clip(np.rint(curves[channel][clipped[..., channel]]), 0, 255).astype(np.uint8)
    return output


def fit_saturation_factor(source: np.ndarray, target: np.ndarray) -> float:
    def saturation(values: np.ndarray) -> float:
        luma = luma_from_values(values)
        return float(np.mean(np.abs(values - luma[:, None])))

    source_sat = saturation(source)
    target_sat = saturation(target)
    if source_sat <= 0.01 or target_sat <= 0.01:
        return 1.0
    return float(np.clip(target_sat / source_sat, 0.75, 1.35))


def apply_saturation_factor(source: np.ndarray, factor: float) -> np.ndarray:
    if abs(factor - 1.0) < 0.01:
        return np.clip(source, 0, 255)
    luma = luma_from_array(source)
    return np.clip(luma[..., None] + ((source - luma[..., None]) * factor), 0, 255)


def save_raw_match_debug(
    debug_dir: Path | None,
    *,
    source_rgb: Image.Image,
    cropped_source: Image.Image,
    denoised_source: Image.Image,
    target_rgb: Image.Image,
    source_fit: Image.Image,
    target_fit: Image.Image,
    luma_matched: Image.Image,
    output_image: Image.Image,
    metadata: dict[str, Any],
) -> None:
    if debug_dir is None:
        return
    try:
        debug_dir.mkdir(parents=True, exist_ok=True)
        source_rgb.save(debug_dir / "01_raw_half_decode.jpg", quality=95)
        cropped_source.save(debug_dir / "02_raw_cropped.jpg", quality=95)
        denoised_source.save(debug_dir / "03_raw_denoised.jpg", quality=95)
        target_rgb.save(debug_dir / "04_embedded_jpeg_target.jpg", quality=95)
        source_fit.save(debug_dir / "05_fit_source.jpg", quality=95)
        target_fit.save(debug_dir / "06_fit_target.jpg", quality=95)
        luma_matched.save(debug_dir / "07_luminance_distribution_match.jpg", quality=95)
        output_image.save(debug_dir / "08_final_distribution_match.jpg", quality=95)
        (debug_dir / "debug.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        return


def image_without_orientation_metadata(image: Image.Image) -> Image.Image:
    clean = image.copy()
    clean.info.pop("exif", None)
    return clean


__all__ = [
    "RAW_MATCH_CHANNEL_BLEND",
    "RAW_MATCH_CURVE_QUANTILES",
    "RAW_MATCH_FIT_EDGE",
    "RAW_MATCH_LUMA_RATIO_MAX",
    "RAW_MATCH_LUMA_RATIO_MIN",
    "apply_channel_curves",
    "apply_luminance_curve",
    "apply_saturation_factor",
    "bounded_fit_size",
    "crop_low_signal_borders",
    "denoise_match_source",
    "distribution_pixels",
    "fit_channel_distribution_curves",
    "fit_distribution_curve",
    "fit_saturation_factor",
    "image_without_orientation_metadata",
    "luma_from_array",
    "luma_from_values",
    "match_raw_preview_to_camera_jpeg",
    "matched_preview_output_size",
    "resize_for_distribution_fit",
    "save_raw_match_debug",
    "smooth_curve",
]
