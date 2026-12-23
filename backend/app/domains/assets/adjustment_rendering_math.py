from __future__ import annotations

from typing import Any

import numpy as np

from backend.app.domains.assets.adjustment_model import (
    DEFAULT_TEMPERATURE_KELVIN,
    clamp_float,
    normalize_curve_points,
)
from backend.app.domains.thumbnails.derivatives import (
    RAW_MATCH_LUMA_RATIO_MAX,
    RAW_MATCH_LUMA_RATIO_MIN,
    fit_distribution_curve,
    luma_from_array,
)


MAX_16BIT = 65535.0


def white_balance_rgb_gains(temperature_kelvin: float, tint: float) -> np.ndarray:
    kelvin = clamp_float(temperature_kelvin, 2000.0, 50000.0)
    warm = np.log2(kelvin / DEFAULT_TEMPERATURE_KELVIN)
    magenta = clamp_float(tint, -150.0, 150.0) / 150.0
    gains = np.array(
        [
            2.0 ** (0.32 * warm + 0.08 * magenta),
            2.0 ** (-0.18 * magenta),
            2.0 ** (-0.32 * warm + 0.08 * magenta),
        ],
        dtype=np.float32,
    )
    return np.clip(gains, 0.35, 2.8)


def apply_scene_linear_contrast(arr: np.ndarray, contrast: float) -> np.ndarray:
    amount = clamp_float(contrast, -100.0, 100.0) / 100.0
    if abs(amount) < 1e-6:
        return arr
    normalized = np.clip(arr / MAX_16BIT, 0.0, 1.0)
    pivot = 0.18
    slope = 1.0 + (amount * 1.65 if amount >= 0 else amount * 0.8)
    contrasted = pivot + ((normalized - pivot) * max(0.05, slope))
    if amount > 0:
        # A gentle scene-linear S-curve gives contrast without crushing all midtones at once.
        contrasted = contrasted + (amount * 0.12 * (contrasted - pivot) * (1.0 - np.abs(contrasted - pivot)))
    return np.clip(contrasted, 0.0, 1.0).astype(np.float32) * MAX_16BIT


def saturation_factor_from_slider(value: float) -> float:
    value = clamp_float(value, -100.0, 100.0)
    if value >= 0:
        return 1.0 + (value / 50.0)
    return max(0.0, 1.0 + (value / 100.0))


def srgb16_to_linear16(arr: np.ndarray) -> np.ndarray:
    srgb = np.clip(arr / MAX_16BIT, 0.0, 1.0)
    linear = np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)
    return linear.astype(np.float32) * MAX_16BIT


def linear16_to_srgb16(arr: np.ndarray) -> np.ndarray:
    linear = np.clip(arr / MAX_16BIT, 0.0, 1.0)
    srgb = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * np.power(linear, 1.0 / 2.4) - 0.055)
    return srgb.astype(np.float32) * MAX_16BIT


def apply_saturation_16(arr: np.ndarray, factor: float) -> np.ndarray:
    luma = luma_from_array(arr / 257.0) * 257.0
    return np.clip(luma[..., None] + ((arr - luma[..., None]) * factor), 0, MAX_16BIT)


def fit_distribution_curve_16(source: np.ndarray, target: np.ndarray) -> np.ndarray:
    curve_8 = fit_distribution_curve(np.clip(source / 257.0, 0, 255), np.clip(target / 257.0, 0, 255))
    return np.interp(np.arange(65536, dtype=np.float32), np.arange(256, dtype=np.float32) * 257.0, curve_8 * 257.0).astype(np.float32)


def fit_channel_distribution_curves_16(source: np.ndarray, target: np.ndarray) -> np.ndarray:
    curves = np.zeros((3, 65536), dtype=np.float32)
    for channel in range(3):
        curves[channel] = fit_distribution_curve_16(source[:, channel], target[:, channel])
    return curves


def apply_luminance_curve_16(arr: np.ndarray, curve: np.ndarray) -> np.ndarray:
    luma = luma16_from_array(arr)
    mapped_luma = curve[np.clip(np.rint(luma), 0, 65535).astype(np.uint16)]
    ratio = np.divide(mapped_luma + 1.0, luma + 1.0, out=np.ones_like(luma), where=(luma >= 0))
    scaled = arr * np.clip(ratio, RAW_MATCH_LUMA_RATIO_MIN, RAW_MATCH_LUMA_RATIO_MAX)[..., None]
    scaled_luma = luma16_from_array(scaled)
    luma_offset = mapped_luma - scaled_luma
    return np.clip(scaled + luma_offset[..., None], 0, MAX_16BIT)


def apply_channel_curves_16(arr: np.ndarray, curves: np.ndarray) -> np.ndarray:
    indices = np.clip(np.rint(arr), 0, 65535).astype(np.uint16)
    out = np.empty_like(arr)
    for channel in range(3):
        out[..., channel] = curves[channel][indices[..., channel]]
    return np.clip(out, 0, MAX_16BIT)


def apply_user_curves_16(arr: np.ndarray, curves: dict[str, list[dict[str, int]]]) -> np.ndarray:
    working = apply_luma_user_curve(arr, curve_lut_16(curves.get("luma")))
    channel_luts = [curve_lut_16(curves.get(channel)) for channel in ("r", "g", "b")]
    indices = np.clip(np.rint(working), 0, 65535).astype(np.uint16)
    output = np.empty_like(working)
    for channel, lut in enumerate(channel_luts):
        output[..., channel] = lut[indices[..., channel]]
    return output


def apply_luma_user_curve(arr: np.ndarray, curve: np.ndarray) -> np.ndarray:
    luma = luma16_from_array(arr)
    mapped_luma = curve[np.clip(np.rint(luma), 0, 65535).astype(np.uint16)]
    ratio = np.divide(mapped_luma + 1.0, luma + 1.0, out=np.ones_like(luma), where=(luma >= 0))
    return np.clip(arr * np.clip(ratio, 0.0, 4.0)[..., None], 0, MAX_16BIT)


def curve_lut_16(points: list[dict[str, int]] | None) -> np.ndarray:
    normalized = normalize_curve_points(points)
    xs = np.array([point["x"] for point in normalized], dtype=np.float32)
    ys = np.array([point["y"] for point in normalized], dtype=np.float32)
    if len(xs) <= 2:
        return np.interp(np.arange(65536, dtype=np.float32), xs, ys).astype(np.float32)
    return pchip_lut_16(xs, ys)


def pchip_lut_16(xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    h = np.diff(xs)
    delta = np.divide(np.diff(ys), h, out=np.zeros_like(h), where=h > 0)
    slopes = np.zeros_like(xs)
    slopes[0] = delta[0]
    slopes[-1] = delta[-1]
    for index in range(1, len(xs) - 1):
        left = delta[index - 1]
        right = delta[index]
        if left == 0 or right == 0 or np.sign(left) != np.sign(right):
            slopes[index] = 0.0
        else:
            slopes[index] = (2.0 * left * right) / (left + right)
    lut = np.empty(65536, dtype=np.float32)
    x_values = np.arange(65536, dtype=np.float32)
    for index in range(len(xs) - 1):
        start = int(max(0, np.floor(xs[index])))
        end = int(min(65535, np.ceil(xs[index + 1])))
        if end < start:
            continue
        segment_x = x_values[start : end + 1]
        width = max(1.0, xs[index + 1] - xs[index])
        t = (segment_x - xs[index]) / width
        h00 = (2.0 * t * t * t) - (3.0 * t * t) + 1.0
        h10 = (t * t * t) - (2.0 * t * t) + t
        h01 = (-2.0 * t * t * t) + (3.0 * t * t)
        h11 = (t * t * t) - (t * t)
        lut[start : end + 1] = (h00 * ys[index]) + (h10 * width * slopes[index]) + (h01 * ys[index + 1]) + (h11 * width * slopes[index + 1])
    return np.clip(lut, 0, MAX_16BIT).astype(np.float32)


def luma16_from_array(arr: np.ndarray) -> np.ndarray:
    return (arr[..., 0] * 0.2126) + (arr[..., 1] * 0.7152) + (arr[..., 2] * 0.0722)


def luma16_from_values(values: np.ndarray) -> np.ndarray:
    return (values[:, 0] * 0.2126) + (values[:, 1] * 0.7152) + (values[:, 2] * 0.0722)


def float_array_to_uint16(arr: np.ndarray) -> np.ndarray:
    return np.clip(np.rint(arr), 0, 65535).astype(np.uint16)


def to_uint8(arr: np.ndarray) -> np.ndarray:
    return np.clip(np.rint(arr / 257.0), 0, 255).astype(np.uint8)
