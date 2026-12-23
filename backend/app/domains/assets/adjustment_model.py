from __future__ import annotations

from typing import Any

import numpy as np

DEFAULT_TEMPERATURE_KELVIN = 5200.0
DEFAULT_CURVE = ((0, 0), (32768, 32768), (65535, 65535))
CHANNELS = ("luma", "r", "g", "b")
MAX_CURVE_POINTS = 16


def default_baseline() -> dict[str, Any]:
    return {
        "temperature_kelvin": DEFAULT_TEMPERATURE_KELVIN,
        "tint": 0.0,
        "source": "fallback",
        "working_domain": "scene-linear",
    }


def default_adjustments(baseline: dict[str, Any] | None = None) -> dict[str, Any]:
    baseline = normalize_baseline(baseline)
    return {
        "temperature_kelvin": baseline["temperature_kelvin"],
        "tint": baseline["tint"],
        "exposure_ev": 0.0,
        "contrast": 0.0,
        "saturation": 0.0,
        "curves": {channel: [{"x": x, "y": y} for x, y in DEFAULT_CURVE] for channel in CHANNELS},
    }


def reset_white_balance(adjustments: dict[str, Any] | None, baseline: dict[str, Any] | None = None) -> dict[str, Any]:
    normalized = normalize_adjustments(adjustments, baseline)
    defaults = default_adjustments(baseline)
    return {**normalized, "temperature_kelvin": defaults["temperature_kelvin"], "tint": defaults["tint"]}


def reset_basic_adjustments(adjustments: dict[str, Any] | None, baseline: dict[str, Any] | None = None) -> dict[str, Any]:
    normalized = normalize_adjustments(adjustments, baseline)
    return {**normalized, "exposure_ev": 0.0, "contrast": 0.0, "saturation": 0.0}


def reset_curves(adjustments: dict[str, Any] | None, baseline: dict[str, Any] | None = None) -> dict[str, Any]:
    normalized = normalize_adjustments(adjustments, baseline)
    return {
        **normalized,
        "curves": {channel: [{"x": x, "y": y} for x, y in DEFAULT_CURVE] for channel in CHANNELS},
    }


def normalize_baseline(payload: dict[str, Any] | None) -> dict[str, Any]:
    payload = payload or {}
    return {
        "temperature_kelvin": clamp_float(payload.get("temperature_kelvin", DEFAULT_TEMPERATURE_KELVIN), 2000.0, 50000.0),
        "tint": clamp_float(payload.get("tint", 0.0), -150.0, 150.0),
        "source": str(payload.get("source") or "fallback"),
        "working_domain": str(payload.get("working_domain") or "scene-linear"),
    }


def normalize_adjustments(payload: dict[str, Any] | None, baseline: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    defaults = default_adjustments(baseline)
    temperature_value = payload.get("temperature_kelvin")
    if temperature_value is None and "temperature" in payload:
        temperature_value = legacy_temperature_to_kelvin(payload.get("temperature"), defaults["temperature_kelvin"])
    exposure_value = payload.get("exposure_ev", payload.get("exposure", defaults["exposure_ev"]))
    normalized = {
        "temperature_kelvin": clamp_float(temperature_value if temperature_value is not None else defaults["temperature_kelvin"], 2000.0, 50000.0),
        "tint": clamp_float(payload.get("tint", defaults["tint"]), -150.0, 150.0),
        "exposure_ev": clamp_float(exposure_value, -5.0, 5.0),
        "contrast": clamp_float(payload.get("contrast", defaults["contrast"]), -100.0, 100.0),
        "saturation": clamp_float(payload.get("saturation", defaults["saturation"]), -100.0, 100.0),
        "curves": {},
    }
    curves = payload.get("curves") if isinstance(payload.get("curves"), dict) else {}
    for channel in CHANNELS:
        normalized["curves"][channel] = normalize_curve_points(curves.get(channel) if isinstance(curves, dict) else None)
    return normalized


def legacy_temperature_to_kelvin(value: Any, baseline_kelvin: float) -> float:
    try:
        delta = float(value)
    except (TypeError, ValueError):
        delta = 0.0
    if not np.isfinite(delta):
        delta = 0.0
    if 2000 <= delta <= 50000:
        return delta
    return baseline_kelvin + (max(-100.0, min(100.0, delta)) * 40.0)


def clamp_float(value: Any, minimum: float, maximum: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = 0.0
    if not np.isfinite(number):
        number = 0.0
    return float(max(minimum, min(maximum, number)))


def normalize_curve_points(points: Any) -> list[dict[str, int]]:
    normalized: list[tuple[int, int]] = [(0, 0), (65535, 65535)]
    if isinstance(points, list):
        for point in points[:MAX_CURVE_POINTS]:
            if not isinstance(point, dict):
                continue
            try:
                x = int(round(float(point.get("x"))))
                y = int(round(float(point.get("y"))))
            except (TypeError, ValueError):
                continue
            x = max(0, min(65535, x))
            y = max(0, min(65535, y))
            normalized.append((x, y))
    by_x: dict[int, int] = {}
    for x, y in sorted(normalized):
        if x in {0, 65535}:
            by_x[x] = x
        else:
            by_x[x] = y
    interior = [(x, y) for x, y in sorted(by_x.items()) if x not in {0, 65535}][: max(0, MAX_CURVE_POINTS - 2)]
    return [{"x": x, "y": y} for x, y in [(0, 0), *interior, (65535, 65535)]]
